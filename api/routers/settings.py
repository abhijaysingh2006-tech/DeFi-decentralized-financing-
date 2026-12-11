"""Settings and Demo Mode crash trigger endpoints."""

import json
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import delete, func, select

from api.auth import RequireAdmin, RequireRead
from api.mode import RequestMode
from demo.local_seed import recompute_protocol_metrics_local, seed_local_demo
from demo.scenarios import HISTORICAL_SCENARIOS
from risk_engine.config import get_active_mode, get_settings, set_active_mode
from risk_engine.db import (
    AlertModel,
    AuditLogModel,
    OracleFeedModel,
    PositionModel,
    ProtocolMetricModel,
)
from risk_engine.models.health_factor import classify_risk_tier

router = APIRouter(prefix="/v1", tags=["settings"])


class DemoCrashRequest(BaseModel):
    scenario: str = "instant_crash"


class ModeSwitchRequest(BaseModel):
    mode: Literal["demo", "live"]


@router.get("/settings")
async def get_system_settings(mode: RequestMode, api_key: str = RequireRead) -> dict[str, object]:
    s = get_settings()
    now = datetime.now(UTC)
    return {
        "as_of": now.isoformat(),
        "data_freshness_seconds": 0.0,
        "data_source": mode,
        "data_mode": mode,
        "default_mode": get_active_mode(),
        "hf_tiers": {"safe": s.hf_tier_safe, "watch": s.hf_tier_watch, "danger": s.hf_tier_danger},
        "weights": {
            "oracle": s.weight_oracle,
            "liquidity": s.weight_liquidity,
            "concentration": s.weight_concentration,
            "cascade": s.weight_cascade,
            "near_liquidation": s.weight_near_liquidation,
        },
        "channels_configured": {
            "webhook": bool(s.alert_webhook_url),
            "discord": bool(s.alert_discord_webhook_url),
            "telegram": bool(s.alert_telegram_bot_token),
            "pagerduty": bool(s.alert_pagerduty_routing_key),
        },
    }


@router.post("/demo/crash")
async def trigger_demo_crash(
    body: DemoCrashRequest,
    request: Request,
    api_key: str = RequireAdmin,
) -> dict[str, object]:
    """Trigger a synthetic market crash / historical replay in Demo Mode."""
    now = datetime.now(UTC)
    redis_client = getattr(request.app.state, "redis", None)
    if redis_client is not None:
        await redis_client.set("demo:crash_trigger", body.scenario, ex=60)
    else:
        steps = HISTORICAL_SCENARIOS.get(body.scenario, HISTORICAL_SCENARIOS["instant_crash"])
        step = steps[-1]
        async with request.app.state.session_factory() as session:
            rows = (
                await session.execute(
                    select(PositionModel)
                    .where(PositionModel.data_source == "demo")
                    .order_by(PositionModel.health_factor.asc())
                    .limit(150)
                )
            ).scalars().all()
            created_alerts: list[AlertModel] = []
            for _idx, r in enumerate(rows):
                asset = next(iter((r.collaterals or {"ETH": r.collateral_usd}).keys()), "ETH")
                mult = step.price_multipliers.get(asset, 0.75)
                r.collateral_usd = round(r.collateral_usd * mult, 2)
                r.health_factor = round((r.collateral_usd * r.weighted_lt) / r.debt_usd if r.debt_usd > 0 else 999.0, 4)
                r.risk_tier = classify_risk_tier(r.health_factor)
                r.updated_at = now
                if r.health_factor < 1.05 and len(created_alerts) < 3:
                    a = AlertModel(
                        rule_id=1,
                        scope_key=f"1:{r.protocol_id}:{r.wallet_address}",
                        dedup_key=f"crash:{r.protocol_id}:{r.wallet_address[:10]}",
                        severity="critical",
                        status="active",
                        message=f"Crash Alert ({step.label}): {r.wallet_address[:10]}... on {r.protocol_id} HF={r.health_factor:.3f}",
                        metric_value=r.health_factor,
                        threshold=1.05,
                        data_source="demo",
                        created_at=now,
                        updated_at=now,
                    )
                    session.add(a)
                    created_alerts.append(a)
            if not created_alerts:
                a = AlertModel(
                    rule_id=1,
                    scope_key="1:aave_v3:system",
                    dedup_key=f"crash:system:{int(now.timestamp())}",
                    severity="critical",
                    status="active",
                    message=f"Crash Alert ({step.label}): Ecosystem collateral drop triggered critical liquidation threshold.",
                    metric_value=0.98,
                    threshold=1.05,
                    data_source="demo",
                    created_at=now,
                    updated_at=now,
                )
                session.add(a)
                created_alerts.append(a)
            oracles = (
                await session.execute(select(OracleFeedModel).where(OracleFeedModel.data_source == "demo"))
            ).scalars().all()
            for o in oracles:
                mult = step.price_multipliers.get(o.symbol, 1.0)
                o.spot_price = round(o.spot_price * mult, 4)
                o.dex_price = round(o.spot_price * (1.0 - step.dex_spread_pct), 4)
                o.staleness_seconds = step.oracle_staleness_s
                o.deviation_pct = round(step.dex_spread_pct * 100.0, 2)
                o.severity = 78.0 if step.dex_spread_pct > 0.05 else 48.0
                o.manipulation_suspected = step.dex_spread_pct > 0.05
                o.updated_at = now
            await session.flush()
            await recompute_protocol_metrics_local(session)

            # Respect Demo Safety: only send to external channels if send_demo_external is enabled
            from alerter.channels import dispatch_with_retry
            from alerter.routing import resolve_target_channels
            from risk_engine.db import AlertDeliveryModel, NotificationSettingsModel

            notif_cfg = (
                await session.execute(select(NotificationSettingsModel).where(NotificationSettingsModel.id == 1))
            ).scalars().first()
            allow_ext = notif_cfg.send_demo_external if notif_cfg else get_settings().allow_demo_external_alerts
            if allow_ext and created_alerts:
                top_alert = created_alerts[0]
                chans = resolve_target_channels(
                    severity="critical",
                    data_source="demo",
                    routing_config=notif_cfg.routing if (notif_cfg and notif_cfg.routing) else None,
                    allow_demo_external=True,
                    in_quiet_hours=False,
                )
                for ch in chans:
                    if ch == "in_app":
                        continue
                    ok, attempts, err = await dispatch_with_retry(
                        ch,
                        {
                            "alert_id": top_alert.id,
                            "severity": "critical",
                            "status": "active",
                            "data_source": "demo",
                            "message": top_alert.message,
                            "metric_value": top_alert.metric_value,
                            "threshold": top_alert.threshold,
                        },
                        max_attempts=1,
                    )
                    session.add(
                        AlertDeliveryModel(
                            alert_id=top_alert.id,
                            channel=ch,
                            status="sent" if ok else "dlq",
                            attempts=attempts,
                            last_error=err,
                            payload={"message": top_alert.message},
                            data_source="demo",
                        )
                    )
            await session.commit()
    async with request.app.state.session_factory() as session:
        session.add(
            AuditLogModel(
                actor=api_key[:8],
                action="trigger_demo_crash",
                resource="demo",
                details={"scenario": body.scenario},
                created_at=now,
            )
        )
        await session.commit()
    return {
        "status": "triggered",
        "scenario": body.scenario,
        "as_of": now.isoformat(),
        "data_freshness_seconds": 0.0,
    }


@router.post("/settings/mode")
async def switch_data_mode(
    body: ModeSwitchRequest,
    request: Request,
    api_key: str = RequireAdmin,
) -> dict[str, object]:
    """Switch active data mode between 'demo' and 'live' at runtime."""
    now = datetime.now(UTC)
    set_active_mode(body.mode)
    session_factory = request.app.state.session_factory
    s = get_settings()

    if body.mode == "demo":
        async with session_factory() as session:
            cnt = (
                await session.execute(
                    select(func.count()).select_from(PositionModel).where(PositionModel.data_source == "demo")
                )
            ).scalar_one()
        if cnt == 0:
            await seed_local_demo(session_factory)
    elif s.effective_rpc_http and "YOUR_ALCHEMY_KEY" not in s.effective_rpc_http:
        async with session_factory() as session:
            cnt = (
                await session.execute(
                    select(func.count()).select_from(PositionModel).where(PositionModel.data_source == "live")
                )
            ).scalar_one()
        if cnt == 0:
            from risk_engine.live_sync import sync_once

            await sync_once()

    async with session_factory() as session:
        session.add(
            AuditLogModel(
                actor=api_key[:8],
                action="switch_data_mode",
                resource="settings",
                details={"mode": body.mode},
                created_at=now,
            )
        )
        await session.commit()

    return {"status": "ok", "data_mode": body.mode, "as_of": now.isoformat(), "data_freshness_seconds": 0.0}


@router.get("/status")
async def get_live_status(request: Request, mode: RequestMode, api_key: str = RequireRead) -> dict[str, Any]:
    """Return live RPC provider, block lag, RPS, 429 count, bootstrap progress, and oracle freshness."""
    now = datetime.now(UTC)
    s = get_settings()
    redis_client = getattr(request.app.state, "redis", None)

    rpc_status: dict[str, Any] = {
        "activeProvider": "none" if mode == "demo" else "primary",
        "activeUrlRedacted": "demo-feeder" if mode == "demo" else "https://eth-mainnet.g.alchemy.com/v2/***",
        "rpsCurrent": 0,
        "rpsLimit": s.rpc_max_requests_per_sec,
        "effectiveBlockRange": s.getlogs_max_block_range,
        "rateLimit429Count1h": 0,
    }
    bootstrap: dict[str, Any] = {
        "status": "synced",
        "progressPct": 100,
        "discoveredWallets": 0,
        "lookbackDays": s.bootstrap_lookback_days,
    }
    latest_block = 0
    indexed_block = 0

    if redis_client is not None:
        try:
            raw_rpc = await redis_client.get("live:rpc_status")
            if raw_rpc:
                rpc_status = json.loads(raw_rpc)
            raw_boot = await redis_client.get("live:bootstrap_status")
            if raw_boot:
                bootstrap = json.loads(raw_boot)
            latest_block = int((await redis_client.get("live:latest_block")) or 0)
            indexed_block = int((await redis_client.get("live:indexed_block")) or 0)
        except Exception:
            pass

    async with request.app.state.session_factory() as session:
        oracles = (
            await session.execute(
                select(OracleFeedModel).where(OracleFeedModel.data_source == mode)
            )
        ).scalars().all()
        if mode == "live" and latest_block == 0:
            max_blk = (
                await session.execute(
                    select(func.max(PositionModel.last_block_number)).where(PositionModel.data_source == "live")
                )
            ).scalar_one()
            latest_block = int(max_blk or 0)
            indexed_block = latest_block

    oracle_freshness = [
        {
            "symbol": o.symbol,
            "staleness_seconds": o.staleness_seconds,
            "heartbeat_seconds": o.heartbeat_seconds,
            "severity": o.severity,
        }
        for o in oracles
    ]

    return {
        "as_of": now.isoformat(),
        "data_freshness_seconds": 0.0,
        "data_source": mode,
        "data_mode": mode,
        "rpc": rpc_status,
        "latest_block": latest_block,
        "indexed_block": indexed_block,
        "block_lag": max(0, latest_block - indexed_block),
        "bootstrap": bootstrap,
        "oracle_feeds": oracle_freshness,
        "coverage_note": (
            f"Based on borrowers active in the last {s.bootstrap_lookback_days} days"
            if mode == "live"
            else "Demo mode (synthetic dataset)"
        ),
    }


@router.post("/demo/reset")
async def reset_demo_data(request: Request, api_key: str = RequireAdmin) -> dict[str, object]:
    """Restore pre-seeded demo data without touching live rows."""
    now = datetime.now(UTC)
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        await session.execute(delete(AlertModel).where(AlertModel.data_source == "demo"))
        await session.execute(delete(ProtocolMetricModel).where(ProtocolMetricModel.data_source == "demo"))
        await session.execute(delete(OracleFeedModel).where(OracleFeedModel.data_source == "demo"))
        await session.execute(delete(PositionModel).where(PositionModel.data_source == "demo"))
        session.add(
            AuditLogModel(
                actor=api_key[:8],
                action="reset_demo_data",
                resource="demo",
                details={},
                created_at=now,
            )
        )
        await session.commit()
    await seed_local_demo(session_factory)
    return {
        "status": "reset",
        "data_source": "demo",
        "as_of": now.isoformat(),
        "data_freshness_seconds": 0.0,
    }


@router.get("/mode/status")
async def get_mode_status(request: Request, mode: RequestMode, api_key: str = RequireRead) -> dict[str, Any]:
    """Return availability, freshness, block lag, and bootstrap status for both 'live' and 'demo'."""
    now = datetime.now(UTC)
    s = get_settings()
    session_factory = request.app.state.session_factory
    redis_client = getattr(request.app.state, "redis", None)

    rpc_configured = bool(s.effective_rpc_http and "YOUR_ALCHEMY_KEY" not in s.effective_rpc_http)
    latest_block = 0
    indexed_block = 0
    bootstrap_status = "synced"
    bootstrap_pct = 100

    if redis_client is not None:
        try:
            latest_block = int((await redis_client.get("live:latest_block")) or 0)
            indexed_block = int((await redis_client.get("live:indexed_block")) or 0)
            raw_boot = await redis_client.get("live:bootstrap_status")
            if raw_boot:
                boot = json.loads(raw_boot)
                bootstrap_status = str(boot.get("status", "synced"))
                bootstrap_pct = int(boot.get("progressPct", 100))
        except Exception:
            pass

    async with session_factory() as session:
        live_cnt = (
            await session.execute(select(func.count()).select_from(PositionModel).where(PositionModel.data_source == "live"))
        ).scalar_one()
        live_max_ts = (
            await session.execute(select(func.max(PositionModel.updated_at)).where(PositionModel.data_source == "live"))
        ).scalar_one()
        if latest_block == 0:
            max_blk = (
                await session.execute(
                    select(func.max(PositionModel.last_block_number)).where(PositionModel.data_source == "live")
                )
            ).scalar_one()
            latest_block = int(max_blk or 0)
            indexed_block = latest_block

        demo_cnt = (
            await session.execute(select(func.count()).select_from(PositionModel).where(PositionModel.data_source == "demo"))
        ).scalar_one()
        demo_max_ts = (
            await session.execute(select(func.max(PositionModel.updated_at)).where(PositionModel.data_source == "demo"))
        ).scalar_one()

    live_age = (
        max(0.0, (now - (live_max_ts.replace(tzinfo=UTC) if live_max_ts.tzinfo is None else live_max_ts)).total_seconds())
        if live_max_ts
        else None
    )
    demo_age = (
        max(0.0, (now - (demo_max_ts.replace(tzinfo=UTC) if demo_max_ts.tzinfo is None else demo_max_ts)).total_seconds())
        if demo_max_ts
        else None
    )

    live_available = rpc_configured and (live_cnt > 0 or bootstrap_status == "bootstrapping")
    if not rpc_configured:
        live_reason: str | None = "No RPC key configured"
    elif bootstrap_status == "bootstrapping":
        live_reason = f"Still syncing {bootstrap_pct}%"
    elif live_cnt == 0:
        live_reason = "No live positions synced yet"
    else:
        live_reason = None

    return {
        "as_of": now.isoformat(),
        "data_freshness_seconds": 0.0,
        "data_source": mode,
        "default_mode": get_active_mode(),
        "active_mode": mode,
        "live": {
            "available": live_available,
            "reason": live_reason,
            "last_updated": live_max_ts.isoformat() if live_max_ts else None,
            "freshness_seconds": round(live_age, 1) if live_age is not None else None,
            "stale": bool(live_age is not None and live_age > 60.0),
            "latest_block": latest_block,
            "indexed_block": indexed_block,
            "block_lag": max(0, latest_block - indexed_block),
            "bootstrap_status": bootstrap_status,
            "bootstrap_progress_pct": bootstrap_pct,
            "position_count": int(live_cnt),
        },
        "demo": {
            "available": demo_cnt > 0,
            "reason": None if demo_cnt > 0 else "Demo dataset not seeded yet",
            "last_updated": demo_max_ts.isoformat() if demo_max_ts else None,
            "freshness_seconds": round(demo_age, 1) if demo_age is not None else None,
            "stale": False,
            "position_count": int(demo_cnt),
        },
    }

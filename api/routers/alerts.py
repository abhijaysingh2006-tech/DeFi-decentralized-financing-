"""Alert rules, alert history, ack/snooze, and test-channel endpoints."""

import time
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, desc, select

from alerter.adapters import ADAPTERS, get_adapter, get_channel_circuit_breaker
from alerter.alarm_manager import AlarmManager
from alerter.channels import dispatch_with_retry
from alerter.routing import DEFAULT_ROUTING, is_in_quiet_hours, resolve_target_channels
from alerter.security import verify_callback_token
from alerter.telegram_bot import handle_telegram_update
from api.auth import RequireAdmin, RequireRead
from api.mode import RequestMode
from api.rate_limit import enforce_rate_limit, get_read_limit
from api.schemas import AlertRuleCreate, AlertRulePatch, AlertRulesResponse, AlertsResponse
from risk_engine.config import get_settings
from risk_engine.db import (
    AlarmStateModel,
    AlertDeliveryModel,
    AlertModel,
    AlertRuleModel,
    AuditLogModel,
    NotificationSettingsModel,
    PushSubscriptionModel,
)

router = APIRouter(prefix="/v1", tags=["alerts"])


class TestChannelRequest(BaseModel):
    channel: str


class SnoozeRequest(BaseModel):
    minutes: int = 30


class NotificationSettingsUpdate(BaseModel):
    routing: dict[str, list[str]] | None = None
    quiet_hours_enabled: bool | None = None
    quiet_hours_start: str | None = None
    quiet_hours_end: str | None = None
    timezone: str | None = None
    digest_enabled: bool | None = None
    send_demo_external: bool | None = None
    escalation_minutes: int | None = Field(default=None, ge=1, le=60)


class PushSubscriptionRequest(BaseModel):
    endpoint: str = Field(min_length=8, max_length=1000)
    p256dh: str = ""
    auth: str = ""


@router.get("/alert-rules", response_model=AlertRulesResponse)
async def list_alert_rules(request: Request, mode: RequestMode, api_key: str = RequireRead) -> AlertRulesResponse:
    await enforce_rate_limit(request, api_key, get_read_limit(), "read")
    now = datetime.now(UTC)
    async with request.app.state.session_factory() as session:
        rows = (
            await session.execute(
                select(AlertRuleModel)
                .where(AlertRuleModel.data_source == mode)
                .order_by(AlertRuleModel.id.asc())
            )
        ).scalars().all()
    rules = [
        {
            "id": r.id,
            "name": r.name,
            "metric": r.metric,
            "operator": r.operator,
            "threshold": r.threshold,
            "clear_threshold": r.clear_threshold,
            "severity": r.severity,
            "scope_type": r.scope_type,
            "scope_value": r.scope_value,
            "channels": r.channels,
            "enabled": r.enabled,
            "data_source": r.data_source,
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    ]
    return AlertRulesResponse(as_of=now, data_freshness_seconds=0.0, data_source=mode, rules=rules)


@router.post("/alert-rules")
async def create_alert_rule(
    body: AlertRuleCreate,
    request: Request,
    mode: RequestMode,
    api_key: str = RequireAdmin,
) -> dict[str, object]:
    now = datetime.now(UTC)
    async with request.app.state.session_factory() as session:
        rule = AlertRuleModel(
            name=body.name,
            metric=body.metric,
            operator=body.operator,
            threshold=body.threshold,
            clear_threshold=body.clear_threshold,
            severity=body.severity,
            scope_type=body.scope_type,
            scope_value=body.scope_value,
            channels=body.channels,
            enabled=body.enabled,
            data_source=mode,
            created_at=now,
            updated_at=now,
        )
        session.add(rule)
        await session.flush()
        session.add(
            AuditLogModel(
                actor=api_key[:8],
                action="create_alert_rule",
                resource=f"alert_rule:{rule.id}",
                details={**body.model_dump(), "data_source": mode},
                created_at=now,
            )
        )
        await session.commit()
    return {
        "id": rule.id,
        "status": "created",
        "data_source": mode,
        "as_of": now.isoformat(),
        "data_freshness_seconds": 0.0,
    }


@router.patch("/alert-rules/{rule_id}")
async def update_alert_rule(
    rule_id: int,
    body: AlertRulePatch,
    request: Request,
    api_key: str = RequireAdmin,
) -> dict[str, object]:
    now = datetime.now(UTC)
    async with request.app.state.session_factory() as session:
        rule = (await session.execute(select(AlertRuleModel).where(AlertRuleModel.id == rule_id))).scalars().first()
        if rule is None:
            raise HTTPException(status_code=404, detail="Alert rule not found")
        updates = body.model_dump(exclude_none=True)
        for k, v in updates.items():
            setattr(rule, k, v)
        rule.updated_at = now
        session.add(
            AuditLogModel(
                actor=api_key[:8],
                action="update_alert_rule",
                resource=f"alert_rule:{rule_id}",
                details=updates,
                created_at=now,
            )
        )
        await session.commit()
    return {"id": rule_id, "status": "updated", "as_of": now.isoformat(), "data_freshness_seconds": 0.0}


@router.post("/alert-rules/test")
async def send_test_alert(
    body: TestChannelRequest,
    request: Request,
    api_key: str = RequireAdmin,
) -> dict[str, object]:
    now = datetime.now(UTC)
    ok, attempts, err = await dispatch_with_retry(
        body.channel,
        {
            "alert_id": 0,
            "severity": "info",
            "status": "active",
            "message": "Test alert from DeFi Protocol Risk Engine",
            "timestamp": now.isoformat(),
        },
        max_attempts=1,
    )
    return {
        "ok": ok,
        "channel": body.channel,
        "attempts": attempts,
        "error": err,
        "as_of": now.isoformat(),
        "data_freshness_seconds": 0.0,
    }


@router.get("/alerts", response_model=AlertsResponse)
async def list_alerts(
    request: Request,
    mode: RequestMode,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    api_key: str = RequireRead,
) -> AlertsResponse:
    await enforce_rate_limit(request, api_key, get_read_limit(), "read")
    now = datetime.now(UTC)
    async with request.app.state.session_factory() as session:
        q = (
            select(AlertModel)
            .where(AlertModel.data_source == mode)
            .order_by(desc(AlertModel.created_at))
            .limit(limit)
        )
        if status_filter:
            q = q.where(AlertModel.status == status_filter)
        rows = (await session.execute(q)).scalars().all()
    alerts = [
        {
            "id": a.id,
            "rule_id": a.rule_id,
            "scope_key": a.scope_key,
            "dedup_key": a.dedup_key,
            "severity": a.severity,
            "status": a.status,
            "message": a.message,
            "metric_value": a.metric_value,
            "threshold": a.threshold,
            "acknowledged_by": a.acknowledged_by,
            "snoozed_until": a.snoozed_until.isoformat() if a.snoozed_until else None,
            "resolved_at": a.resolved_at.isoformat() if a.resolved_at else None,
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]
    return AlertsResponse(as_of=now, data_freshness_seconds=0.0, data_source=mode, alerts=alerts)


@router.post("/alerts/{alert_id}/ack")
async def acknowledge_alert(
    alert_id: int,
    request: Request,
    api_key: str = RequireRead,
) -> dict[str, object]:
    now = datetime.now(UTC)
    mgr = AlarmManager(getattr(request.app.state, "redis", None))
    async with request.app.state.session_factory() as session:
        alarm = await mgr.acknowledge_alarm(session, alert_id, actor=api_key[:8], now=now)
        if alarm is None:
            raise HTTPException(status_code=404, detail="Alert not found")
        session.add(
            AuditLogModel(
                actor=api_key[:8],
                action="alert_acknowledged",
                details={"alert_id": alert_id, "data_source": alarm.data_source},
            )
        )
        await session.commit()
    return {"id": alert_id, "status": "acknowledged", "as_of": now.isoformat(), "data_freshness_seconds": 0.0}


@router.post("/alerts/{alert_id}/snooze")
async def snooze_alert(
    alert_id: int,
    body: SnoozeRequest,
    request: Request,
    api_key: str = RequireRead,
) -> dict[str, object]:
    now = datetime.now(UTC)
    mgr = AlarmManager(getattr(request.app.state, "redis", None))
    async with request.app.state.session_factory() as session:
        alarm = await mgr.snooze_alarm(session, alert_id, minutes=body.minutes, actor=api_key[:8], now=now)
        if alarm is None:
            raise HTTPException(status_code=404, detail="Alert not found")
    return {"id": alert_id, "status": "snoozed", "as_of": now.isoformat(), "data_freshness_seconds": 0.0}


def _channel_status_list() -> list[dict[str, Any]]:
    cb = get_channel_circuit_breaker()
    out: list[dict[str, Any]] = []
    for name, adapter in ADAPTERS.items():
        ok, reason = adapter.validate_config()
        if cb.is_open(name):
            st = "failing"
            reason = "Circuit breaker open (recent failures)"
        elif ok:
            st = "connected"
        else:
            st = "not_configured"
        out.append({"channel": name, "status": st, "reason": reason})
    return out


@router.get("/notifications/settings")
async def get_notification_settings(
    request: Request,
    mode: RequestMode,
    api_key: str = RequireRead,
) -> dict[str, Any]:
    await enforce_rate_limit(request, api_key, get_read_limit(), "read")
    s = get_settings()
    now = datetime.now(UTC)
    async with request.app.state.session_factory() as session:
        cfg = (await session.execute(select(NotificationSettingsModel).where(NotificationSettingsModel.id == 1))).scalars().first()

    routing = cfg.routing if (cfg and cfg.routing) else DEFAULT_ROUTING
    return {
        "as_of": now.isoformat(),
        "data_freshness_seconds": 0.0,
        "data_source": mode,
        "routing": routing,
        "quiet_hours_enabled": cfg.quiet_hours_enabled if cfg else True,
        "quiet_hours_start": cfg.quiet_hours_start if cfg else s.alert_quiet_hours_start,
        "quiet_hours_end": cfg.quiet_hours_end if cfg else s.alert_quiet_hours_end,
        "timezone": cfg.timezone if cfg else s.alert_timezone,
        "digest_enabled": cfg.digest_enabled if cfg else False,
        "send_demo_external": cfg.send_demo_external if cfg else s.allow_demo_external_alerts,
        "escalation_minutes": cfg.escalation_minutes if cfg else 5,
        "vapid_public_key": s.vapid_public_key,
        "channels": _channel_status_list(),
    }


@router.put("/notifications/settings")
async def update_notification_settings(
    body: NotificationSettingsUpdate,
    request: Request,
    mode: RequestMode,
    api_key: str = RequireAdmin,
) -> dict[str, Any]:
    s = get_settings()
    now = datetime.now(UTC)
    async with request.app.state.session_factory() as session:
        cfg = (await session.execute(select(NotificationSettingsModel).where(NotificationSettingsModel.id == 1))).scalars().first()
        if cfg is None:
            cfg = NotificationSettingsModel(
                id=1,
                routing=DEFAULT_ROUTING,
                quiet_hours_enabled=True,
                quiet_hours_start=s.alert_quiet_hours_start,
                quiet_hours_end=s.alert_quiet_hours_end,
                timezone=s.alert_timezone,
                digest_enabled=False,
                send_demo_external=s.allow_demo_external_alerts,
                escalation_minutes=5,
                updated_at=now,
            )
            session.add(cfg)
        updates = body.model_dump(exclude_none=True)
        for k, v in updates.items():
            setattr(cfg, k, v)
        cfg.updated_at = now
        session.add(
            AuditLogModel(
                actor=api_key[:8],
                action="update_notification_settings",
                resource="notification_settings",
                details=updates,
                created_at=now,
            )
        )
        await session.commit()
    return {"status": "updated", "data_source": mode, "as_of": now.isoformat(), "data_freshness_seconds": 0.0}


@router.post("/notifications/test")
async def test_notification_channel(
    body: TestChannelRequest,
    request: Request,
    mode: RequestMode,
    api_key: str = RequireAdmin,
) -> dict[str, Any]:
    await enforce_rate_limit(request, api_key, 10, "notif_test")
    now = datetime.now(UTC)
    adapter = get_adapter(body.channel)
    if adapter is None:
        raise HTTPException(status_code=400, detail=f"Unknown channel: {body.channel}")
    ok, msg = await adapter.test(data_mode=mode)
    return {
        "ok": ok,
        "channel": body.channel,
        "message": msg,
        "data_source": mode,
        "as_of": now.isoformat(),
        "data_freshness_seconds": 0.0,
    }


@router.get("/alerts/deliveries")
async def list_alert_deliveries(
    request: Request,
    mode: RequestMode,
    limit: int = Query(default=100, ge=1, le=500),
    api_key: str = RequireRead,
) -> dict[str, Any]:
    await enforce_rate_limit(request, api_key, get_read_limit(), "read")
    now = datetime.now(UTC)
    async with request.app.state.session_factory() as session:
        rows = (
            await session.execute(
                select(AlertDeliveryModel)
                .where(AlertDeliveryModel.data_source == mode)
                .order_by(desc(AlertDeliveryModel.id))
                .limit(limit)
            )
        ).scalars().all()
    return {
        "as_of": now.isoformat(),
        "data_freshness_seconds": 0.0,
        "data_source": mode,
        "deliveries": [
            {
                "id": d.id,
                "alert_id": d.alert_id,
                "channel": d.channel,
                "status": d.status,
                "attempts": d.attempts,
                "latency_ms": d.latency_ms,
                "last_error": d.last_error,
                "created_at": d.created_at.isoformat(),
            }
            for d in rows
        ],
    }


@router.post("/alerts/{alert_id}/resend")
async def resend_alert_notifications(
    alert_id: int,
    request: Request,
    mode: RequestMode,
    api_key: str = RequireAdmin,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    s = get_settings()
    async with request.app.state.session_factory() as session:
        alert = (
            await session.execute(
                select(AlertModel).where(AlertModel.id == alert_id, AlertModel.data_source == mode)
            )
        ).scalars().first()
        if alert is None:
            raise HTTPException(status_code=404, detail="Alert not found")
        cfg = (await session.execute(select(NotificationSettingsModel).where(NotificationSettingsModel.id == 1))).scalars().first()
        allow_demo_ext = cfg.send_demo_external if cfg else s.allow_demo_external_alerts
        quiet_now = bool(cfg.quiet_hours_enabled and is_in_quiet_hours(now, cfg.timezone, cfg.quiet_hours_start, cfg.quiet_hours_end)) if cfg else False
        channels = resolve_target_channels(
            severity=alert.severity,
            data_source=mode,
            routing_config=cfg.routing if (cfg and cfg.routing) else None,
            allow_demo_external=allow_demo_ext,
            in_quiet_hours=quiet_now,
        )
        payload = {
            "alert_id": alert.id,
            "severity": alert.severity,
            "status": alert.status,
            "data_source": mode,
            "message": alert.message,
            "metric_value": alert.metric_value,
            "threshold": alert.threshold,
            "timestamp": now.isoformat(),
        }
        results = []
        for ch in channels:
            t0 = time.perf_counter()
            ok, attempts, err = await dispatch_with_retry(ch, payload, max_attempts=2)
            lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            session.add(
                AlertDeliveryModel(
                    alert_id=alert.id,
                    channel=ch,
                    status="sent" if ok else "dlq",
                    attempts=attempts,
                    latency_ms=lat_ms,
                    last_error=err,
                    payload=payload,
                    data_source=mode,
                )
            )
            results.append({"channel": ch, "ok": ok, "attempts": attempts, "error": err})
        await session.commit()
    skipped_reason = (
        "Demo external channels are OFF. Enable 'Send demo alerts to my channels' to dispatch to Telegram/ntfy."
        if (mode == "demo" and not allow_demo_ext)
        else None
    )
    return {
        "alert_id": alert_id,
        "results": results,
        "skipped_reason": skipped_reason,
        "data_source": mode,
        "as_of": now.isoformat(),
    }


@router.post("/notifications/push/subscribe")
async def subscribe_web_push(
    body: PushSubscriptionRequest,
    request: Request,
    api_key: str = RequireRead,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    async with request.app.state.session_factory() as session:
        existing = (
            await session.execute(select(PushSubscriptionModel).where(PushSubscriptionModel.endpoint == body.endpoint))
        ).scalars().first()
        if existing is None:
            session.add(PushSubscriptionModel(endpoint=body.endpoint, p256dh=body.p256dh, auth=body.auth, created_at=now))
            await session.commit()
    return {"status": "subscribed", "as_of": now.isoformat()}


@router.post("/notifications/push/unsubscribe")
async def unsubscribe_web_push(
    body: PushSubscriptionRequest,
    request: Request,
    api_key: str = RequireRead,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    async with request.app.state.session_factory() as session:
        await session.execute(delete(PushSubscriptionModel).where(PushSubscriptionModel.endpoint == body.endpoint))
        await session.commit()
    return {"status": "unsubscribed", "as_of": now.isoformat()}


@router.get("/alerts/alarm-states")
async def list_alarm_states(
    request: Request,
    mode: RequestMode,
    api_key: str = RequireRead,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    async with request.app.state.session_factory() as session:
        rows = (
            await session.execute(
                select(AlarmStateModel)
                .where(AlarmStateModel.data_source == mode)
                .order_by(desc(AlarmStateModel.updated_at))
                .limit(100)
            )
        ).scalars().all()
        states = [
            {
                "alert_id": r.alert_id,
                "data_source": r.data_source,
                "severity": r.severity,
                "state": r.state,
                "repeat_count": r.repeat_count,
                "max_repeats": r.max_repeats,
                "interval_minutes": r.interval_minutes,
                "next_repeat_at": r.next_repeat_at.isoformat() if r.next_repeat_at else None,
                "acknowledged_by": r.acknowledged_by,
                "acknowledged_at": r.acknowledged_at.isoformat() if r.acknowledged_at else None,
                "snoozed_until": r.snoozed_until.isoformat() if r.snoozed_until else None,
                "muted_until": r.muted_until.isoformat() if r.muted_until else None,
                "updated_at": r.updated_at.isoformat(),
            }
            for r in rows
        ]
    return {"alarm_states": states, "data_source": mode, "as_of": now.isoformat()}


@router.post("/alerts/callback/ack")
async def callback_ack_alert(
    request: Request,
    token: str = Query(..., min_length=10),
) -> dict[str, Any]:
    """Signed one-time callback endpoint for ntfy 'Acknowledge' action button."""
    s = get_settings()
    ok, parsed = verify_callback_token(token, s.alarm_callback_secret)
    if not ok:
        raise HTTPException(status_code=403, detail=parsed.get("error", "Invalid callback token"))
    alert_id = int(parsed["alert_id"])
    data_source = parsed.get("extra") or None
    now = datetime.now(UTC)
    mgr = AlarmManager(getattr(request.app.state, "redis", None))
    async with request.app.state.session_factory() as session:
        alarm = await mgr.acknowledge_alarm(
            session, alert_id, actor="ntfy-button", data_source=data_source, now=now
        )
        if alarm is None:
            raise HTTPException(status_code=404, detail="Alert not found")
        session.add(
            AuditLogModel(
                actor="ntfy-button",
                action="callback_ack",
                details={"alert_id": alert_id, "data_source": alarm.data_source},
            )
        )
        await session.commit()
    return {"ok": True, "alert_id": alert_id, "status": "acknowledged", "state": alarm.state}


@router.post("/alerts/callback/snooze")
async def callback_snooze_alert(
    request: Request,
    token: str = Query(..., min_length=10),
    minutes: int = Query(15, ge=1, le=1440),
) -> dict[str, Any]:
    """Signed one-time callback endpoint for external snooze buttons."""
    s = get_settings()
    ok, parsed = verify_callback_token(token, s.alarm_callback_secret)
    if not ok:
        raise HTTPException(status_code=403, detail=parsed.get("error", "Invalid callback token"))
    alert_id = int(parsed["alert_id"])
    data_source = parsed.get("extra") or None
    now = datetime.now(UTC)
    mgr = AlarmManager(getattr(request.app.state, "redis", None))
    async with request.app.state.session_factory() as session:
        alarm = await mgr.snooze_alarm(
            session, alert_id, minutes=minutes, actor="callback-button", data_source=data_source, now=now
        )
        if alarm is None:
            raise HTTPException(status_code=404, detail="Alert not found")
    return {"ok": True, "alert_id": alert_id, "status": "snoozed", "state": alarm.state}


@router.post("/telegram/webhook")
async def telegram_webhook(request: Request) -> dict[str, Any]:
    """Optional Telegram webhook receiver when TELEGRAM_MODE=webhook."""
    s = get_settings()
    if s.telegram_webhook_secret:
        hdr = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if hdr != s.telegram_webhook_secret:
            raise HTTPException(status_code=403, detail="Invalid Telegram webhook secret")
    update = await request.json()
    mgr = AlarmManager(getattr(request.app.state, "redis", None))
    async with request.app.state.session_factory() as session:
        return await handle_telegram_update(update, session, mgr)


@router.post("/notifications/test-alarm")
async def send_test_alarm(
    request: Request,
    mode: RequestMode,
    api_key: str = RequireAdmin,
) -> dict[str, Any]:
    """Send a clearly labeled TEST Critical alarm (with 2-repeat cap) to phone channels."""
    await enforce_rate_limit(request, key=f"test-alarm:{api_key}", limit=5, window_seconds=60)
    now = datetime.now(UTC)
    mgr = AlarmManager(getattr(request.app.state, "redis", None))
    async with request.app.state.session_factory() as session:
        alert = AlertModel(
            rule_id=0,
            scope_key="test:phone-alarm",
            dedup_key=f"test-alarm:{int(now.timestamp())}",
            severity="critical",
            status="active",
            message="[TEST ALARM] Phone alarm verification — press Acknowledge to stop repeats.",
            metric_value=92.5,
            threshold=80.0,
            data_source=mode,
            created_at=now,
            updated_at=now,
        )
        session.add(alert)
        await session.flush()

        payload: dict[str, Any] = {
            "alert_id": alert.id,
            "severity": "critical",
            "status": "active",
            "data_source": mode,
            "message": alert.message,
            "metric_value": 92.5,
            "threshold": 80.0,
            "timestamp": now.isoformat(),
        }
        results: list[dict[str, Any]] = []
        telegram_refs: list[dict[str, Any]] = []
        for ch in ("telegram", "ntfy"):
            adapter = get_adapter(ch)
            ok_cfg, err_cfg = adapter.validate_config()
            if not ok_cfg:
                results.append({"channel": ch, "ok": False, "error": err_cfg or "Not configured"})
                continue
            t0 = time.perf_counter()
            ok, attempts, err = await dispatch_with_retry(ch, payload, max_attempts=2)
            lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            if ch == "telegram" and payload.get("_telegram_message_refs"):
                telegram_refs.extend(payload["_telegram_message_refs"])
            session.add(
                AlertDeliveryModel(
                    alert_id=alert.id,
                    channel=ch,
                    status="sent" if ok else "dlq",
                    attempts=attempts,
                    latency_ms=lat_ms,
                    last_error=err,
                    payload={k: v for k, v in payload.items() if not k.startswith("_")},
                    data_source=mode,
                )
            )
            results.append({"channel": ch, "ok": ok, "attempts": attempts, "error": err})

        await session.commit()
        await mgr.register_critical_alarm(
            session,
            alert,
            interval_minutes=1,
            max_repeats=2,
            telegram_message_ids=telegram_refs,
            now=now,
        )
    return {"alert_id": alert.id, "results": results, "data_source": mode, "as_of": now.isoformat()}


@router.post("/alerts/mute-all")
async def mute_all_alarms(
    request: Request,
    mode: RequestMode,
    minutes: int = Query(60, ge=1, le=1440),
    api_key: str = RequireRead,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    mgr = AlarmManager(getattr(request.app.state, "redis", None))
    async with request.app.state.session_factory() as session:
        until = await mgr.mute_all(session, mode, minutes=minutes, actor=api_key[:8], now=now)
    return {"status": "muted", "data_source": mode, "muted_until": until.isoformat()}


@router.post("/alerts/unmute-all")
async def unmute_all_alarms(
    request: Request,
    mode: RequestMode,
    api_key: str = RequireRead,
) -> dict[str, Any]:
    mgr = AlarmManager(getattr(request.app.state, "redis", None))
    async with request.app.state.session_factory() as session:
        await mgr.unmute_all(session, mode)
    return {"status": "unmuted", "data_source": mode}

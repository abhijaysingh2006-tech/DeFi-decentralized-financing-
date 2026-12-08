"""WARM (15-60s) & COLD (5m) batch worker for trajectories, concentration, composite & cascade."""

import asyncio
import json
import time
from datetime import UTC, datetime
from typing import Any

import redis.asyncio as aioredis
from prometheus_client import start_http_server
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from risk_engine.adapters.base import Position
from risk_engine.config import get_settings
from risk_engine.db import (
    OracleFeedModel,
    PositionModel,
    ProtocolMetricModel,
    get_async_session_factory,
)
from risk_engine.logging_config import setup_logging
from risk_engine.metrics import (
    COLD_CASCADE_DURATION_SECONDS,
    COMPOSITE_SCORE_GAUGE,
    TRACKED_POSITIONS_GAUGE,
    WARM_BATCH_DURATION_SECONDS,
)
from risk_engine.models.cascade import CASCADE_PRESETS, DexPoolConfig, run_cascade_simulation
from risk_engine.models.composite import ScoreWeights, compute_composite_score
from risk_engine.models.concentration import compute_concentration_metrics

STREAM_ALERTS = "stream:alerts"
STREAM_UPDATES = "stream:updates"
logger = setup_logging("risk-batch", get_settings().log_level)


def _db_pos_to_canonical(row: PositionModel) -> Position:
    return Position(
        chain_id=row.chain_id,
        protocol_id=row.protocol_id,
        market_id=row.market_id,
        wallet_address=row.wallet_address,
        collateral_usd=row.collateral_usd,
        debt_usd=row.debt_usd,
        weighted_lt=row.weighted_lt,
        health_factor=row.health_factor,
        liquidation_price_by_asset=row.liquidation_prices or {},
        collaterals_usd=row.collaterals or {},
        debts_usd=row.debts or {},
        asset_lt={k: row.weighted_lt for k in (row.collaterals or {})},
    )


async def run_warm_pass(redis_client: aioredis.Redis, session_factory: Any) -> None:
    """Recompute concentration, near-liquidation share, and composite score per protocol/market."""
    t0 = time.perf_counter()
    settings = get_settings()
    now = datetime.now(UTC)
    weights = ScoreWeights(
        oracle=settings.weight_oracle,
        liquidity=settings.weight_liquidity,
        concentration=settings.weight_concentration,
        cascade=settings.weight_cascade,
        near_liquidation=settings.weight_near_liquidation,
    )

    async with session_factory() as session:
        pos_rows = (await session.execute(select(PositionModel))).scalars().all()
        oracle_rows = (await session.execute(select(OracleFeedModel))).scalars().all()

        max_oracle_sev = max((o.severity for o in oracle_rows), default=0.0)
        grouped: dict[tuple[int, str, str], list[Position]] = {}
        for r in pos_rows:
            key = (r.chain_id, r.protocol_id, r.market_id)
            grouped.setdefault(key, []).append(_db_pos_to_canonical(r))

        cached_cascade_raw = await redis_client.get("cascade:latest:drop_20")
        cached_cascade = json.loads(cached_cascade_raw) if cached_cascade_raw else {}

        for (chain_id, protocol_id, market_id), positions in grouped.items():
            total_col = sum(p.collateral_usd for p in positions)
            total_debt = sum(p.debt_usd for p in positions)
            util_pct = (total_debt / total_col * 100.0) if total_col > 0 else 0.0

            near_liq_positions = [p for p in positions if p.health_factor < settings.hf_tier_watch and p.debt_usd > 0]
            near_liq_debt = sum(p.debt_usd for p in near_liq_positions)
            near_liq_pct = (near_liq_debt / total_debt * 100.0) if total_debt > 0 else 0.0

            conc = compute_concentration_metrics(positions)
            cascade_pct = float(cached_cascade.get("liquidated_pct_by_protocol", {}).get(protocol_id, near_liq_pct * 1.4))

            comp = compute_composite_score(
                oracle_score=max_oracle_sev,
                liquidity_utilization_pct=util_pct,
                hhi=conc.hhi,
                cascade_liquidated_pct=cascade_pct,
                near_liquidation_debt_pct=near_liq_pct,
                weights=weights,
            )

            stmt = pg_insert(ProtocolMetricModel).values(
                chain_id=chain_id,
                protocol_id=protocol_id,
                market_id=market_id,
                total_collateral_usd=round(total_col, 2),
                total_debt_usd=round(total_debt, 2),
                utilization_pct=round(util_pct, 2),
                composite_score=comp.total_score,
                oracle_score=comp.components[0].raw_score,
                liquidity_score=comp.components[1].raw_score,
                concentration_score=comp.components[2].raw_score,
                cascade_score=comp.components[3].raw_score,
                near_liquidation_score=comp.components[4].raw_score,
                score_breakdown={"headline": comp.headline, "status": comp.status, "components": [c.model_dump() for c in comp.components]},
                hhi=conc.hhi,
                top1_share=conc.top1_share,
                top5_share=conc.top5_share,
                top10_share=conc.top10_share,
                contagion_exposure_usd=conc.contagion_exposure_usd,
                near_liquidation_count=len(near_liq_positions),
                position_count=len(positions),
                updated_at=now,
            ).on_conflict_do_update(
                index_elements=["chain_id", "protocol_id", "market_id"],
                set_={
                    "total_collateral_usd": round(total_col, 2),
                    "total_debt_usd": round(total_debt, 2),
                    "utilization_pct": round(util_pct, 2),
                    "composite_score": comp.total_score,
                    "oracle_score": comp.components[0].raw_score,
                    "liquidity_score": comp.components[1].raw_score,
                    "concentration_score": comp.components[2].raw_score,
                    "cascade_score": comp.components[3].raw_score,
                    "near_liquidation_score": comp.components[4].raw_score,
                    "score_breakdown": {"headline": comp.headline, "status": comp.status, "components": [c.model_dump() for c in comp.components]},
                    "hhi": conc.hhi,
                    "top1_share": conc.top1_share,
                    "top5_share": conc.top5_share,
                    "top10_share": conc.top10_share,
                    "contagion_exposure_usd": conc.contagion_exposure_usd,
                    "near_liquidation_count": len(near_liq_positions),
                    "position_count": len(positions),
                    "updated_at": now,
                },
            )
            await session.execute(stmt)
            TRACKED_POSITIONS_GAUGE.labels(protocol_id=protocol_id).set(len(positions))
            COMPOSITE_SCORE_GAUGE.labels(protocol_id=protocol_id).set(comp.total_score)

            if comp.total_score >= 50.0:
                await redis_client.xadd(
                    STREAM_ALERTS,
                    {
                        "data": json.dumps(
                            {
                                "metric": "composite_score",
                                "scope_type": "protocol",
                                "scope_key": f"{chain_id}:{protocol_id}",
                                "value": comp.total_score,
                                "message": f"{protocol_id} composite risk score reached {comp.total_score:.1f}/100 ({comp.status})",
                                "timestamp": now.isoformat(),
                            }
                        )
                    },
                )

        await session.commit()

    await redis_client.set("risk:last_warm_ts", now.isoformat())
    await redis_client.xadd(
        STREAM_UPDATES,
        {"data": json.dumps({"type": "metrics_refresh", "timestamp": now.isoformat()})},
    )
    WARM_BATCH_DURATION_SECONDS.observe(time.perf_counter() - t0)


async def run_cold_pass(redis_client: aioredis.Redis, session_factory: Any) -> None:
    """Run full liquidation cascade simulation on preset shocks and cache in Redis."""
    t0 = time.perf_counter()
    async with session_factory() as session:
        pos_rows = (await session.execute(select(PositionModel))).scalars().all()
        oracle_rows = (await session.execute(select(OracleFeedModel))).scalars().all()

    if not pos_rows:
        return

    positions = [_db_pos_to_canonical(r) for r in pos_rows]
    base_prices = {o.symbol: o.spot_price for o in oracle_rows} or {
        "ETH": 2500.0,
        "wstETH": 2950.0,
        "WBTC": 65000.0,
        "CRV": 0.45,
        "USDC": 1.0,
        "DAI": 1.0,
    }
    pools = {
        o.symbol: DexPoolConfig(symbol=o.symbol, depth_usd=max(1_000_000.0, o.dex_depth_usd))
        for o in oracle_rows
    }

    for preset_name, shocks in CASCADE_PRESETS.items():
        res = run_cascade_simulation(positions, base_prices, shocks, pools=pools)
        payload = res.model_dump()
        total_debt = sum(p.debt_usd for p in positions) or 1.0
        payload["liquidated_pct"] = (res.total_liquidated_usd / total_debt) * 100.0
        await redis_client.set(f"cascade:latest:{preset_name}", json.dumps(payload), ex=600)

    COLD_CASCADE_DURATION_SECONDS.observe(time.perf_counter() - t0)


async def run_batch_worker() -> None:
    settings = get_settings()
    start_http_server(9102)
    redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)
    session_factory = get_async_session_factory()

    last_cold = 0.0
    logger.info("risk-batch worker started (warm=%ss, cold=%ss)", settings.warm_interval_seconds, settings.cold_interval_seconds)
    while True:
        try:
            now_mono = time.monotonic()
            if now_mono - last_cold >= settings.cold_interval_seconds:
                await run_cold_pass(redis_client, session_factory)
                last_cold = now_mono
            await run_warm_pass(redis_client, session_factory)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.exception("Batch worker error: %s", exc)
        await asyncio.sleep(settings.warm_interval_seconds)


if __name__ == "__main__":
    asyncio.run(run_batch_worker())

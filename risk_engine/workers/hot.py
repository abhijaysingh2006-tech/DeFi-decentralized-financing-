"""HOT-path worker: consumes Redis Streams events and performs incremental updates (<3s)."""

import asyncio
import contextlib
import json
import time
from datetime import UTC, datetime
from typing import Any

import redis.asyncio as aioredis
from prometheus_client import start_http_server
from sqlalchemy.dialects.postgresql import insert as pg_insert

from risk_engine.adapters import get_adapter
from risk_engine.config import get_settings
from risk_engine.db import (
    OracleFeedModel,
    PositionModel,
    PositionTrajectoryModel,
    get_async_session_factory,
)
from risk_engine.logging_config import setup_logging
from risk_engine.metrics import EVENTS_PROCESSED_TOTAL, HOT_PATH_LATENCY_SECONDS
from risk_engine.models.health_factor import TierThresholds, classify_risk_tier
from risk_engine.models.oracle_health import (
    OracleFeedConfig,
    OracleObservation,
    evaluate_oracle_health,
)

STREAM_EVENTS = "stream:events"
STREAM_UPDATES = "stream:updates"
STREAM_ALERTS = "stream:alerts"
CONSUMER_GROUP = "risk-hot-group"
CONSUMER_NAME = "risk-hot-1"

logger = setup_logging("risk-hot", get_settings().log_level)


def should_write_trajectory(
    prev_hf: float | None,
    new_hf: float,
    last_written_at: datetime | None,
    now: datetime,
    epsilon: float,
    max_interval_seconds: int,
) -> bool:
    """Write-volume control: write only if |dHF| > epsilon or interval >= N seconds."""
    if prev_hf is None or last_written_at is None:
        return True
    if abs(new_hf - prev_hf) > epsilon:
        return True
    return (now - last_written_at).total_seconds() >= max_interval_seconds


async def process_event_payload(
    payload: dict[str, Any],
    redis_client: aioredis.Redis,
    session_factory: Any,
    trajectory_cache: dict[tuple[int, str, str, str], tuple[float, datetime]],
) -> None:
    """Process a single event (position_update or oracle_tick) incrementally."""
    t0 = time.perf_counter()
    settings = get_settings()
    now = datetime.now(UTC)
    event_type = str(payload.get("event_type", "position_update"))
    protocol_id = str(payload.get("protocol_id", "aave_v3"))

    if event_type == "oracle_tick":
        chain_id = int(payload["chain_id"])
        feed_id = str(payload["feed_id"])
        symbol = str(payload["symbol"])
        cfg = OracleFeedConfig(
            chain_id=chain_id,
            feed_id=feed_id,
            symbol=symbol,
            heartbeat_seconds=int(payload.get("heartbeat_seconds", 3600)),
            deviation_threshold=float(payload.get("deviation_threshold", 0.01)),
            decimals=int(payload.get("decimals", 8)),
        )
        obs = OracleObservation(
            spot_price=float(payload["spot_price"]),
            twap_price=float(payload["twap_price"]),
            dex_price=float(payload["dex_price"]),
            dex_depth_usd=float(payload.get("dex_depth_usd", 10_000_000.0)),
            staleness_seconds=float(payload.get("staleness_seconds", 0.0)),
            l2_sequencer_up=bool(payload.get("l2_sequencer_up", True)),
            previous_spread_ticks=int(payload.get("previous_spread_ticks", 0)),
        )
        res = evaluate_oracle_health(cfg, obs)

        async with session_factory() as session:
            stmt = pg_insert(OracleFeedModel).values(
                chain_id=chain_id,
                feed_id=feed_id,
                symbol=symbol,
                heartbeat_seconds=cfg.heartbeat_seconds,
                deviation_threshold=cfg.deviation_threshold,
                decimals=cfg.decimals,
                spot_price=obs.spot_price,
                twap_price=obs.twap_price,
                dex_price=obs.dex_price,
                dex_depth_usd=obs.dex_depth_usd,
                staleness_seconds=res.staleness_seconds,
                deviation_pct=res.deviation_pct,
                l2_sequencer_up=res.l2_sequencer_ok,
                severity=res.severity,
                manipulation_suspected=res.manipulation_suspected,
                persisted_spread_ticks=res.persisted_spread_ticks,
                updated_at=now,
            ).on_conflict_do_update(
                index_elements=["chain_id", "feed_id"],
                set_={
                    "spot_price": obs.spot_price,
                    "twap_price": obs.twap_price,
                    "dex_price": obs.dex_price,
                    "dex_depth_usd": obs.dex_depth_usd,
                    "staleness_seconds": res.staleness_seconds,
                    "deviation_pct": res.deviation_pct,
                    "l2_sequencer_up": res.l2_sequencer_ok,
                    "severity": res.severity,
                    "manipulation_suspected": res.manipulation_suspected,
                    "persisted_spread_ticks": res.persisted_spread_ticks,
                    "updated_at": now,
                },
            )
            await session.execute(stmt)
            await session.commit()

        await redis_client.set(f"price:{symbol}", str(obs.spot_price))
        if res.severity >= 20.0:
            await redis_client.xadd(
                STREAM_ALERTS,
                {
                    "data": json.dumps(
                        {
                            "metric": "oracle_severity",
                            "scope_type": "market",
                            "scope_key": f"{chain_id}:{feed_id}",
                            "value": res.severity,
                            "message": f"Oracle {symbol} severity {res.severity:.0f}/100 "
                            f"(stale={res.is_stale}, manip={res.manipulation_suspected})",
                            "timestamp": now.isoformat(),
                        }
                    )
                },
            )
        await redis_client.xadd(
            STREAM_UPDATES,
            {"data": json.dumps({"type": "oracle_update", "symbol": symbol, "severity": res.severity})},
        )
    else:
        raw_state = payload.get("raw_state", payload)
        prices = payload.get("prices", {})
        adapter = get_adapter(protocol_id)
        pos = adapter.to_position(raw_state, prices)
        thresholds = TierThresholds(
            safe=settings.hf_tier_safe,
            watch=settings.hf_tier_watch,
            danger=settings.hf_tier_danger,
        )
        tier = classify_risk_tier(pos.health_factor, thresholds)
        key = (pos.chain_id, pos.protocol_id, pos.market_id, pos.wallet_address)

        async with session_factory() as session:
            stmt = pg_insert(PositionModel).values(
                chain_id=pos.chain_id,
                protocol_id=pos.protocol_id,
                market_id=pos.market_id,
                wallet_address=pos.wallet_address,
                collateral_usd=pos.collateral_usd,
                debt_usd=pos.debt_usd,
                weighted_lt=pos.weighted_lt,
                health_factor=pos.health_factor,
                hf_slope_per_hour=0.0,
                estimated_ttl_hours=None,
                risk_tier=tier,
                liquidation_prices=pos.liquidation_price_by_asset,
                collaterals=pos.collaterals_usd,
                debts=pos.debts_usd,
                raw_state=raw_state,
                last_block_number=int(payload.get("block_number", 0)),
                updated_at=now,
            ).on_conflict_do_update(
                index_elements=["chain_id", "protocol_id", "market_id", "wallet_address"],
                set_={
                    "collateral_usd": pos.collateral_usd,
                    "debt_usd": pos.debt_usd,
                    "weighted_lt": pos.weighted_lt,
                    "health_factor": pos.health_factor,
                    "risk_tier": tier,
                    "liquidation_prices": pos.liquidation_price_by_asset,
                    "collaterals": pos.collaterals_usd,
                    "debts": pos.debts_usd,
                    "raw_state": raw_state,
                    "last_block_number": int(payload.get("block_number", 0)),
                    "updated_at": now,
                },
            )
            await session.execute(stmt)

            prev_entry = trajectory_cache.get(key)
            prev_hf = prev_entry[0] if prev_entry else None
            last_ts = prev_entry[1] if prev_entry else None
            if should_write_trajectory(
                prev_hf,
                pos.health_factor,
                last_ts,
                now,
                settings.trajectory_hf_epsilon,
                settings.trajectory_max_interval_seconds,
            ):
                traj_stmt = pg_insert(PositionTrajectoryModel).values(
                    ts=now,
                    chain_id=pos.chain_id,
                    protocol_id=pos.protocol_id,
                    market_id=pos.market_id,
                    wallet_address=pos.wallet_address,
                    health_factor=pos.health_factor,
                    collateral_usd=pos.collateral_usd,
                    debt_usd=pos.debt_usd,
                ).on_conflict_do_nothing()
                await session.execute(traj_stmt)
                trajectory_cache[key] = (pos.health_factor, now)

            await session.commit()

        if pos.health_factor < settings.hf_tier_danger and pos.debt_usd > 0:
            await redis_client.xadd(
                STREAM_ALERTS,
                {
                    "data": json.dumps(
                        {
                            "metric": "health_factor",
                            "scope_type": "wallet",
                            "scope_key": f"{pos.chain_id}:{pos.protocol_id}:{pos.wallet_address}",
                            "value": pos.health_factor,
                            "message": f"Wallet {pos.wallet_address[:10]}... on {pos.protocol_id} "
                            f"HF dropped to {pos.health_factor:.3f} (${pos.debt_usd:,.0f} debt)",
                            "timestamp": now.isoformat(),
                        }
                    )
                },
            )

    EVENTS_PROCESSED_TOTAL.labels(protocol_id=protocol_id, event_type=event_type).inc()
    HOT_PATH_LATENCY_SECONDS.observe(time.perf_counter() - t0)


async def run_hot_worker() -> None:
    settings = get_settings()
    start_http_server(9101)
    redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)
    session_factory = get_async_session_factory()
    trajectory_cache: dict[tuple[int, str, str, str], tuple[float, datetime]] = {}

    with contextlib.suppress(Exception):
        await redis_client.xgroup_create(STREAM_EVENTS, CONSUMER_GROUP, id="0", mkstream=True)

    logger.info("risk-hot worker started, listening on %s", STREAM_EVENTS)
    while True:
        try:
            messages: Any = await redis_client.xreadgroup(
                CONSUMER_GROUP,
                CONSUMER_NAME,
                {STREAM_EVENTS: ">"},
                count=100,
                block=1000,
            )
            if not messages:
                continue
            for _stream, entries in messages:
                for msg_id, fields in entries:
                    try:
                        payload = json.loads(fields.get("data", "{}"))
                        await process_event_payload(
                            payload, redis_client, session_factory, trajectory_cache
                        )
                    except Exception as exc:
                        logger.exception("Failed processing event %s: %s", msg_id, exc)
                    finally:
                        await redis_client.xack(STREAM_EVENTS, CONSUMER_GROUP, msg_id)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.exception("Hot worker loop error: %s", exc)
            await asyncio.sleep(1.0)


if __name__ == "__main__":
    asyncio.run(run_hot_worker())

"""Demo feeder: seeds ~20k realistic positions, streams price walks & crash scenarios."""

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

import numpy as np
import redis.asyncio as aioredis
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from demo.scenarios import HISTORICAL_SCENARIOS
from risk_engine.config import get_settings
from risk_engine.db import (
    AlertRuleModel,
    OracleFeedModel,
    PositionModel,
    PositionTrajectoryModel,
    get_async_session_factory,
)
from risk_engine.logging_config import setup_logging
from risk_engine.models.health_factor import TierThresholds, classify_risk_tier
from risk_engine.workers.batch import run_cold_pass, run_warm_pass

STREAM_EVENTS = "stream:events"
STREAM_ALERTS = "stream:alerts"
logger = setup_logging("demo-feeder", get_settings().log_level)

BASE_PRICES: dict[str, float] = {
    "ETH": 2500.0,
    "wstETH": 2950.0,
    "WBTC": 65000.0,
    "CRV": 0.45,
    "USDC": 1.0,
    "DAI": 1.0,
}

PROTOCOLS = [
    ("aave_v3", "aave_v3_core", 0.825, 0.05),
    ("compound_v3", "compound_v3_usdc", 0.85, 0.07),
    ("maker", "ETH-A", 1.0 / 1.45, 0.13),
    ("morpho_blue", "morpho_wsteth_usdc", 0.86, 0.044),
]

ASSETS = ["ETH", "wstETH", "WBTC", "CRV"]


async def seed_default_rules(session_factory: Any) -> None:
    async with session_factory() as session:
        count = (await session.execute(select(func.count()).select_from(AlertRuleModel))).scalar_one()
        if count > 0:
            return
        now = datetime.now(UTC)
        defaults = [
            AlertRuleModel(
                name="Critical Health Factor (<1.05)",
                metric="health_factor",
                operator="lt",
                threshold=1.05,
                clear_threshold=1.15,
                severity="critical",
                scope_type="wallet",
                scope_value="*",
                channels=["in_app", "webhook"],
                enabled=True,
                created_at=now,
                updated_at=now,
            ),
            AlertRuleModel(
                name="Oracle Health Degradation (>45)",
                metric="oracle_severity",
                operator="gt",
                threshold=45.0,
                clear_threshold=30.0,
                severity="warning",
                scope_type="market",
                scope_value="*",
                channels=["in_app", "webhook"],
                enabled=True,
                created_at=now,
                updated_at=now,
            ),
            AlertRuleModel(
                name="Protocol Composite Risk High (>50)",
                metric="composite_score",
                operator="gt",
                threshold=50.0,
                clear_threshold=40.0,
                severity="critical",
                scope_type="protocol",
                scope_value="*",
                channels=["in_app", "webhook"],
                enabled=True,
                created_at=now,
                updated_at=now,
            ),
        ]
        session.add_all(defaults)
        await session.commit()


async def seed_demo_positions(session_factory: Any, count: int, seed: int) -> None:
    """Bulk-seed ~20k synthetic positions if positions table is empty."""
    settings = get_settings()
    async with session_factory() as session:
        existing = (await session.execute(select(func.count()).select_from(PositionModel))).scalar_one()
        if existing >= count:
            logger.info("Positions already seeded (%s rows), skipping", existing)
            return

    rng = np.random.default_rng(seed)
    now = datetime.now(UTC)
    thresholds = TierThresholds(
        safe=settings.hf_tier_safe,
        watch=settings.hf_tier_watch,
        danger=settings.hf_tier_danger,
    )

    # Seed oracle feeds
    async with session_factory() as session:
        for idx, sym in enumerate(["ETH", "wstETH", "WBTC", "CRV", "USDC", "DAI"]):
            p = BASE_PRICES[sym]
            stmt = pg_insert(OracleFeedModel).values(
                chain_id=1,
                feed_id=f"{sym}-USD",
                symbol=sym,
                heartbeat_seconds=3600,
                deviation_threshold=0.01 if sym != "CRV" else 0.02,
                decimals=8,
                spot_price=p,
                twap_price=p * 0.999,
                dex_price=p * 1.001,
                dex_depth_usd=45_000_000.0 if sym in ("ETH", "WBTC") else (15_000_000.0 if sym == "wstETH" else 1_800_000.0),
                staleness_seconds=45.0 + idx * 10,
                deviation_pct=0.1,
                l2_sequencer_up=True,
                severity=5.0,
                manipulation_suspected=False,
                persisted_spread_ticks=0,
                updated_at=now,
            ).on_conflict_do_nothing()
            await session.execute(stmt)
        await session.commit()

    batch_size = 2000
    for start in range(0, count, batch_size):
        end = min(count, start + batch_size)
        rows = []
        traj_rows = []
        for i in range(start, end):
            proto_idx = i % len(PROTOCOLS)
            proto_id, market_id, lt, _bonus = PROTOCOLS[proto_idx]
            asset = ASSETS[int(rng.integers(0, len(ASSETS)))]
            # Log-normal collateral from $2k to $5M+
            col_usd = float(np.clip(rng.lognormal(mean=10.0, sigma=1.45), 2_000.0, 12_000_000.0))
            # Target HF distribution: ~70% Safe, ~18% Watch, ~8% Danger, ~4% Critical
            target_hf = float(np.clip(rng.normal(loc=1.85, scale=0.45), 1.01, 4.5))
            debt_usd = (col_usd * lt) / target_hf
            tier = classify_risk_tier(target_hf, thresholds)
            wallet = f"0x{i + 1:040x}"
            price = BASE_PRICES[asset]
            liq_price = price / target_hf

            rows.append(
                {
                    "chain_id": 1,
                    "protocol_id": proto_id,
                    "market_id": market_id,
                    "wallet_address": wallet,
                    "collateral_usd": round(col_usd, 2),
                    "debt_usd": round(debt_usd, 2),
                    "weighted_lt": round(lt, 4),
                    "health_factor": round(target_hf, 4),
                    "hf_slope_per_hour": round(float(rng.normal(0.0, 0.015)), 5),
                    "estimated_ttl_hours": None,
                    "risk_tier": tier,
                    "liquidation_prices": {asset: round(liq_price, 4)},
                    "collaterals": {asset: round(col_usd, 2)},
                    "debts": {"USDC": round(debt_usd, 2)},
                    "raw_state": {"demo": True, "asset": asset},
                    "last_block_number": 19500000 + i,
                    "updated_at": now,
                }
            )
            if i < 500:  # seed initial trajectory points for top 500 wallets
                traj_rows.append(
                    {
                        "ts": now,
                        "chain_id": 1,
                        "protocol_id": proto_id,
                        "market_id": market_id,
                        "wallet_address": wallet,
                        "health_factor": round(target_hf, 4),
                        "collateral_usd": round(col_usd, 2),
                        "debt_usd": round(debt_usd, 2),
                    }
                )

        async with session_factory() as session:
            await session.execute(pg_insert(PositionModel).values(rows).on_conflict_do_nothing())
            if traj_rows:
                await session.execute(pg_insert(PositionTrajectoryModel).values(traj_rows).on_conflict_do_nothing())
            await session.commit()

    logger.info("Seeded %s demo positions", count)


async def apply_price_shock(
    session_factory: Any,
    redis_client: aioredis.Redis,
    multipliers: dict[str, float],
    staleness_s: float = 30.0,
    dex_spread_pct: float = 0.002,
) -> None:
    """Update oracle feeds and emit sample hot-path position & oracle events."""
    now = datetime.now(UTC)
    for sym, mult in multipliers.items():
        spot = BASE_PRICES[sym] * mult
        oracle_event = {
            "event_type": "oracle_tick",
            "chain_id": 1,
            "feed_id": f"{sym}-USD",
            "symbol": sym,
            "spot_price": round(spot, 4),
            "twap_price": round(spot * (1.0 + dex_spread_pct * 0.5), 4),
            "dex_price": round(spot * (1.0 - dex_spread_pct), 4),
            "dex_depth_usd": 1_200_000.0 if sym == "CRV" or dex_spread_pct > 0.03 else 30_000_000.0,
            "staleness_seconds": staleness_s,
            "l2_sequencer_up": True,
            "previous_spread_ticks": 3 if dex_spread_pct > 0.02 else 0,
        }
        await redis_client.xadd(STREAM_EVENTS, {"data": json.dumps(oracle_event)})

    # Also update a sample of risky positions directly in DB & emit alert signals for <3s response
    async with session_factory() as session:
        rows = (
            await session.execute(
                select(PositionModel).order_by(PositionModel.health_factor.asc()).limit(50)
            )
        ).scalars().all()
        for r in rows:
            asset = next(iter((r.collaterals or {"ETH": r.collateral_usd}).keys()), "ETH")
            mult = multipliers.get(asset, 1.0)
            new_col = r.collateral_usd * mult
            new_hf = (new_col * r.weighted_lt) / r.debt_usd if r.debt_usd > 0 else 999.0
            r.collateral_usd = round(new_col, 2)
            r.health_factor = round(new_hf, 4)
            r.risk_tier = classify_risk_tier(new_hf)
            r.updated_at = now
            if new_hf < 1.05:
                await redis_client.xadd(
                    STREAM_ALERTS,
                    {
                        "data": json.dumps(
                            {
                                "metric": "health_factor",
                                "scope_type": "wallet",
                                "scope_key": f"1:{r.protocol_id}:{r.wallet_address}",
                                "value": new_hf,
                                "message": f"Crash alert: {r.wallet_address[:10]}... on {r.protocol_id} HF={new_hf:.3f}",
                                "timestamp": now.isoformat(),
                            }
                        )
                    },
                )
        await session.commit()


async def run_demo_feeder() -> None:
    settings = get_settings()
    redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)
    session_factory = get_async_session_factory()

    await seed_default_rules(session_factory)
    await seed_demo_positions(session_factory, settings.demo_position_count, settings.demo_seed)
    await run_warm_pass(redis_client, session_factory)
    await run_cold_pass(redis_client, session_factory)

    rng = np.random.default_rng(settings.demo_seed)
    logger.info("demo-feeder running (tick=%sms)", settings.demo_tick_interval_ms)

    while True:
        try:
            trigger = await redis_client.get("demo:crash_trigger")
            if trigger:
                await redis_client.delete("demo:crash_trigger")
                steps = HISTORICAL_SCENARIOS.get(trigger, HISTORICAL_SCENARIOS["instant_crash"])
                logger.info("Replaying scenario: %s", trigger)
                for step in steps:
                    await apply_price_shock(
                        session_factory,
                        redis_client,
                        step.price_multipliers,
                        staleness_s=step.oracle_staleness_s,
                        dex_spread_pct=step.dex_spread_pct,
                    )
                    await run_warm_pass(redis_client, session_factory)
                    await asyncio.sleep(1.5)
            else:
                # Normal random-walk tick
                mults = {
                    sym: float(np.clip(1.0 + rng.normal(0.0, 0.004), 0.96, 1.04))
                    for sym in ASSETS
                }
                await apply_price_shock(session_factory, redis_client, mults, staleness_s=float(rng.integers(15, 180)))
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.exception("Demo feeder tick error: %s", exc)
        await asyncio.sleep(settings.demo_tick_interval_ms / 1000.0)


if __name__ == "__main__":
    asyncio.run(run_demo_feeder())

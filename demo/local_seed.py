"""Local SQLite demo seeder for running without Docker/TimescaleDB/Redis."""

from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
from sqlalchemy import func, select

from risk_engine.adapters.base import Position
from risk_engine.db import (
    AlertModel,
    AlertRuleModel,
    OracleFeedModel,
    PositionModel,
    PositionTrajectoryModel,
    ProtocolMetricModel,
)
from risk_engine.models.composite import compute_composite_score
from risk_engine.models.concentration import compute_concentration_metrics
from risk_engine.models.health_factor import classify_risk_tier

BASE_PRICES: dict[str, float] = {
    "ETH": 2500.0,
    "wstETH": 2950.0,
    "WBTC": 65000.0,
    "CRV": 0.45,
    "USDC": 1.0,
    "DAI": 1.0,
}

PROTOCOLS = [
    ("aave_v3", "aave_v3_core", 0.825),
    ("compound_v3", "compound_v3_usdc", 0.85),
    ("maker", "ETH-A", 1.0 / 1.45),
    ("morpho_blue", "morpho_wsteth_usdc", 0.86),
]

ASSETS = ["ETH", "wstETH", "WBTC", "CRV"]


async def recompute_protocol_metrics_local(session: Any) -> None:
    now = datetime.now(UTC)
    pos_rows = (
        await session.execute(select(PositionModel).where(PositionModel.data_source == "demo"))
    ).scalars().all()
    oracle_rows = (
        await session.execute(select(OracleFeedModel).where(OracleFeedModel.data_source == "demo"))
    ).scalars().all()
    max_oracle = max((o.severity for o in oracle_rows), default=8.0)

    grouped: dict[tuple[int, str, str], list[Position]] = {}
    for r in pos_rows:
        grouped.setdefault((r.chain_id, r.protocol_id, r.market_id), []).append(
            Position(
                chain_id=r.chain_id,
                protocol_id=r.protocol_id,
                market_id=r.market_id,
                wallet_address=r.wallet_address,
                collateral_usd=r.collateral_usd,
                debt_usd=r.debt_usd,
                weighted_lt=r.weighted_lt,
                health_factor=r.health_factor,
                collaterals_usd=r.collaterals or {},
                debts_usd=r.debts or {},
                asset_lt={k: r.weighted_lt for k in (r.collaterals or {})},
            )
        )

    for (chain_id, proto_id, market_id), positions in grouped.items():
        total_col = sum(p.collateral_usd for p in positions)
        total_debt = sum(p.debt_usd for p in positions)
        util = (total_debt / total_col * 100.0) if total_col > 0 else 0.0
        near_liq = [p for p in positions if p.health_factor < 1.2 and p.debt_usd > 0]
        near_liq_pct = (sum(p.debt_usd for p in near_liq) / total_debt * 100.0) if total_debt > 0 else 0.0
        conc = compute_concentration_metrics(positions)
        comp = compute_composite_score(
            oracle_score=max_oracle,
            liquidity_utilization_pct=util,
            hhi=conc.hhi,
            cascade_liquidated_pct=near_liq_pct * 1.4,
            near_liquidation_debt_pct=near_liq_pct,
        )
        existing = (
            await session.execute(
                select(ProtocolMetricModel).where(
                    ProtocolMetricModel.chain_id == chain_id,
                    ProtocolMetricModel.protocol_id == proto_id,
                    ProtocolMetricModel.market_id == market_id,
                    ProtocolMetricModel.data_source == "demo",
                )
            )
        ).scalars().first()
        if existing is None:
            existing = ProtocolMetricModel(chain_id=chain_id, protocol_id=proto_id, market_id=market_id)
            session.add(existing)
        existing.total_collateral_usd = round(total_col, 2)
        existing.total_debt_usd = round(total_debt, 2)
        existing.utilization_pct = round(util, 2)
        existing.composite_score = comp.total_score
        existing.oracle_score = comp.components[0].raw_score
        existing.liquidity_score = comp.components[1].raw_score
        existing.concentration_score = comp.components[2].raw_score
        existing.cascade_score = comp.components[3].raw_score
        existing.near_liquidation_score = comp.components[4].raw_score
        existing.score_breakdown = {
            "headline": comp.headline,
            "status": comp.status,
            "components": [c.model_dump() for c in comp.components],
        }
        existing.hhi = conc.hhi
        existing.top1_share = conc.top1_share
        existing.top5_share = conc.top5_share
        existing.top10_share = conc.top10_share
        existing.contagion_exposure_usd = conc.contagion_exposure_usd
        existing.near_liquidation_count = len(near_liq)
        existing.position_count = len(positions)
        existing.updated_at = now


async def seed_local_demo(session_factory: Any) -> None:
    """Seed local SQLite DB with realistic demo data if empty."""
    async with session_factory() as session:
        count = (
            await session.execute(
                select(func.count()).select_from(PositionModel).where(PositionModel.data_source == "demo")
            )
        ).scalar_one()
        if count > 0:
            return

        now = datetime.now(UTC)
        rng = np.random.default_rng(42)

        # 1. Oracles
        for idx, (sym, price) in enumerate(BASE_PRICES.items()):
            session.add(
                OracleFeedModel(
                    chain_id=1,
                    feed_id=f"{sym}-USD",
                    symbol=sym,
                    heartbeat_seconds=3600,
                    deviation_threshold=0.01 if sym != "CRV" else 0.02,
                    decimals=8,
                    spot_price=price,
                    twap_price=round(price * 0.999, 4),
                    dex_price=round(price * 1.001, 4),
                    dex_depth_usd=45_000_000.0 if sym in ("ETH", "WBTC") else (15_000_000.0 if sym == "wstETH" else 1_800_000.0),
                    staleness_seconds=3850.0 if sym == "CRV" else 40.0 + idx * 15,
                    deviation_pct=0.12 + idx * 0.03,
                    l2_sequencer_up=True,
                    severity=42.0 if sym == "CRV" else 8.0,
                    manipulation_suspected=False,
                    persisted_spread_ticks=0,
                    updated_at=now,
                )
            )

        # 2. Positions (2,000 for fast local startup)
        for i in range(2000):
            proto_id, market_id, lt = PROTOCOLS[i % len(PROTOCOLS)]
            asset = ASSETS[int(rng.integers(0, len(ASSETS)))]
            col_usd = float(np.clip(rng.lognormal(mean=10.0, sigma=1.35), 2_000.0, 8_000_000.0))
            hf = float(np.clip(rng.normal(loc=1.80, scale=0.45), 1.01, 4.2))
            debt_usd = (col_usd * lt) / hf
            tier = classify_risk_tier(hf)
            wallet = f"0x{i + 1:040x}"
            slope = round(float(rng.normal(0.0, 0.015)), 5)
            ttl = round((hf - 1.0) / (-slope), 2) if (slope < -1e-4 and hf > 1.0) else None
            liq_price = BASE_PRICES[asset] / hf

            session.add(
                PositionModel(
                    chain_id=1,
                    protocol_id=proto_id,
                    market_id=market_id,
                    wallet_address=wallet,
                    collateral_usd=round(col_usd, 2),
                    debt_usd=round(debt_usd, 2),
                    weighted_lt=round(lt, 4),
                    health_factor=round(hf, 4),
                    hf_slope_per_hour=slope,
                    estimated_ttl_hours=ttl,
                    risk_tier=tier,
                    liquidation_prices={asset: round(liq_price, 4)},
                    collaterals={asset: round(col_usd, 2)},
                    debts={"USDC": round(debt_usd, 2)},
                    raw_state={"demo": True, "asset": asset},
                    last_block_number=19500000 + i,
                    updated_at=now,
                )
            )
            if i < 40:
                for h in range(6):
                    session.add(
                        PositionTrajectoryModel(
                            ts=now - timedelta(hours=5 - h),
                            chain_id=1,
                            protocol_id=proto_id,
                            market_id=market_id,
                            wallet_address=wallet,
                            health_factor=round(max(1.01, hf + (5 - h) * (-slope)), 4),
                            collateral_usd=round(col_usd, 2),
                            debt_usd=round(debt_usd, 2),
                        )
                    )

        # 3. Default alert rules & initial alert
        session.add(
            AlertRuleModel(
                name="Critical Health Factor (<1.05)",
                metric="health_factor",
                operator="lt",
                threshold=1.05,
                clear_threshold=1.15,
                severity="critical",
                scope_type="wallet",
                scope_value="*",
                channels=["in_app"],
                enabled=True,
                created_at=now,
                updated_at=now,
            )
        )
        session.add(
            AlertModel(
                rule_id=1,
                scope_key="1:aave_v3:0x0000000000000000000000000000000000000001",
                dedup_key="1:1:aave_v3:0x001",
                severity="warning",
                status="active",
                message="CRV-USD DEX spread widened to 0.8% on thin liquidity ($1.8M depth)",
                metric_value=22.0,
                threshold=20.0,
                created_at=now,
                updated_at=now,
            )
        )

        await session.flush()
        await recompute_protocol_metrics_local(session)
        await session.commit()

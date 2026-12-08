"""Golden tests for Concentration, HHI, Correlation & Composite Score."""

import pandas as pd
import pytest

from risk_engine.adapters.base import Position
from risk_engine.models.composite import ScoreWeights, compute_composite_score
from risk_engine.models.concentration import compute_concentration_metrics


def test_concentration_hhi_and_contagion() -> None:
    positions = [
        Position(
            chain_id=1,
            protocol_id="aave_v3",
            market_id="core",
            wallet_address="0x1",
            collateral_usd=200.0,
            debt_usd=50.0,
            weighted_lt=0.8,
            health_factor=3.2,
            collaterals_usd={"ETH": 200.0},
        ),
        Position(
            chain_id=1,
            protocol_id="aave_v3",
            market_id="core",
            wallet_address="0x2",
            collateral_usd=200.0,
            debt_usd=50.0,
            weighted_lt=0.8,
            health_factor=3.2,
            collaterals_usd={"wstETH": 200.0},
        ),
    ]
    returns = pd.DataFrame(
        {
            "ETH": [0.01, -0.02, 0.03, -0.01],
            "wstETH": [0.01, -0.02, 0.03, -0.01],
        }
    )
    res = compute_concentration_metrics(positions, returns_df=returns, correlation_threshold=0.7)
    # Equal 50/50 split -> HHI = 0.5^2 + 0.5^2 = 0.5
    assert res.top1_share == pytest.approx(0.5, rel=1e-6)
    assert res.hhi == pytest.approx(0.5, rel=1e-6)
    assert res.contagion_exposure_usd == pytest.approx(100.0, rel=1e-6)


def test_composite_score_explainability() -> None:
    res = compute_composite_score(
        oracle_score=40.0,
        liquidity_utilization_pct=80.0,
        hhi=0.125,  # 50/100 normalized
        cascade_liquidated_pct=12.5,  # 50/100 normalized
        near_liquidation_debt_pct=7.5,  # 50/100 normalized
        weights=ScoreWeights(oracle=25, liquidity=20, concentration=15, cascade=25, near_liquidation=15),
    )
    assert len(res.components) == 5
    sum_contrib = sum(c.contribution for c in res.components)
    assert res.total_score == pytest.approx(sum_contrib, abs=0.05)
    assert 0.0 <= res.total_score <= 100.0

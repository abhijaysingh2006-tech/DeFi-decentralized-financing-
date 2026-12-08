"""Golden tests for Health Factor trajectory & risk tier classification."""

import pytest

from risk_engine.models.health_factor import (
    classify_risk_tier,
    compute_health_factor,
    compute_hf_trajectory,
)


def test_compute_health_factor_golden() -> None:
    hf = compute_health_factor(
        collaterals_usd={"ETH": 20_000.0, "WBTC": 10_000.0},
        asset_lt={"ETH": 0.80, "WBTC": 0.75},
        debt_usd=15_000.0,
    )
    # (16000 + 7500) / 15000 = 1.566666...
    assert hf == pytest.approx(23500.0 / 15000.0, rel=1e-9)


def test_classify_risk_tier() -> None:
    assert classify_risk_tier(1.8) == "Safe"
    assert classify_risk_tier(1.3) == "Watch"
    assert classify_risk_tier(1.1) == "Danger"
    assert classify_risk_tier(1.02) == "Critical"


def test_hf_trajectory_slope_and_ttl() -> None:
    # Linear drop: HF drops by 0.05 per hour: 1.40 -> 1.35 -> 1.30 -> 1.25
    t = [0.0, 1.0, 2.0, 3.0]
    hf = [1.40, 1.35, 1.30, 1.25]
    res = compute_hf_trajectory(t, hf)
    assert res.slope_per_hour == pytest.approx(-0.05, rel=1e-6)
    # TTL = (1.25 - 1.0) / 0.05 = 5.0 hours
    assert res.estimated_ttl_hours == pytest.approx(5.0, rel=1e-6)
    assert res.trend == "deteriorating"
    assert res.risk_tier == "Watch"

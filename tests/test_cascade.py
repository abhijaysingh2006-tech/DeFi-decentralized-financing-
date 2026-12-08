"""Golden and Hypothesis property-based tests for Liquidation Cascade Simulator."""

from hypothesis import given, settings
from hypothesis import strategies as st

from risk_engine.adapters.base import Position
from risk_engine.models.cascade import (
    DexPoolConfig,
    compute_dex_price_impact,
    run_cascade_simulation,
)


def _sample_positions() -> list[Position]:
    return [
        Position(
            chain_id=1,
            protocol_id="aave_v3",
            market_id="aave_v3_core",
            wallet_address=f"0xw{i}",
            collateral_usd=100_000.0,
            debt_usd=75_000.0 if i == 0 else 50_000.0,
            weighted_lt=0.80,
            health_factor=(80_000.0 / 75_000.0) if i == 0 else (80_000.0 / 50_000.0),
            collaterals_usd={"ETH": 100_000.0},
            debts_usd={"USDC": 75_000.0 if i == 0 else 50_000.0},
            asset_lt={"ETH": 0.80},
            close_factor=0.5,
            liquidation_bonus=0.05,
        )
        for i in range(5)
    ]


def test_cascade_golden_drop() -> None:
    positions = _sample_positions()
    res = run_cascade_simulation(
        positions=positions,
        base_prices={"ETH": 2500.0, "USDC": 1.0},
        shocks_pct={"ETH": -0.20},
        pools={"ETH": DexPoolConfig(symbol="ETH", curve_type="uniswap_v2", depth_usd=10_000_000.0)},
    )
    assert res.converged
    assert res.total_liquidated_positions >= 1
    assert res.total_liquidated_usd > 0.0
    assert res.iterations <= 15


@given(
    sell_a=st.floats(min_value=0.0, max_value=1e9, allow_nan=False, allow_infinity=False),
    sell_b=st.floats(min_value=0.0, max_value=1e9, allow_nan=False, allow_infinity=False),
    depth=st.floats(min_value=1000.0, max_value=1e9, allow_nan=False, allow_infinity=False),
)
def test_price_impact_monotonic_and_bounded(sell_a: float, sell_b: float, depth: float) -> None:
    pool = DexPoolConfig(symbol="ETH", curve_type="uniswap_v2", depth_usd=depth)
    ia = compute_dex_price_impact(sell_a, pool)
    ib = compute_dex_price_impact(sell_b, pool)
    assert 0.0 <= ia < 1.0
    assert 0.0 <= ib < 1.0
    if sell_a <= sell_b:
        assert ia <= ib + 1e-12


@given(
    shock=st.floats(min_value=-0.90, max_value=0.0, allow_nan=False, allow_infinity=False),
    depth=st.floats(min_value=100_000.0, max_value=1e9, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=30)
def test_cascade_always_terminates(shock: float, depth: float) -> None:
    positions = _sample_positions()
    res = run_cascade_simulation(
        positions=positions,
        base_prices={"ETH": 2500.0, "USDC": 1.0},
        shocks_pct={"ETH": shock},
        pools={"ETH": DexPoolConfig(symbol="ETH", depth_usd=depth)},
        max_iterations=15,
    )
    assert res.iterations <= 15
    assert res.total_liquidated_usd >= 0.0
    assert res.total_bad_debt_usd >= 0.0

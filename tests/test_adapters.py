"""Golden tests for protocol adapters (Aave v3, Compound v3, MakerDAO, Morpho Blue)."""

import pytest

from risk_engine.adapters import (
    AaveV3Adapter,
    CompoundV3Adapter,
    MakerAdapter,
    MorphoBlueAdapter,
    get_adapter,
)


def test_aave_v3_scaled_balance_and_emode() -> None:
    adapter = AaveV3Adapter()
    prices = {"wstETH": 3000.0, "WETH": 2500.0}
    raw = {
        "chain_id": 1,
        "market_id": "aave_v3_core",
        "wallet_address": "0xabc",
        "emode_category_id": 1,
        "emode_lt": "0.95",
        "emode_liquidation_bonus": 0.01,
        "reserves": [
            {
                "symbol": "wstETH",
                "decimals": 18,
                "scaled_atoken_balance": str(10 * 10**18),
                "liquidity_index": str(int(1.1 * 10**27)),
                "scaled_variable_debt": "0",
                "variable_borrow_index": str(10**27),
                "liquidation_threshold": "0.81",
                "emode_category_id": 1,
            },
            {
                "symbol": "WETH",
                "decimals": 18,
                "scaled_atoken_balance": "0",
                "liquidity_index": str(10**27),
                "scaled_variable_debt": str(8 * 10**18),
                "variable_borrow_index": str(int(1.05 * 10**27)),
                "liquidation_threshold": "0.825",
                "emode_category_id": 1,
            },
        ],
    }
    pos = adapter.to_position(raw, prices)
    # Collateral = 10 * 1.1 * 3000 = 33,000 USD
    # Debt = 8 * 1.05 * 2500 = 21,000 USD
    # eMode LT = 0.95 -> HF = (33000 * 0.95) / 21000 = 1.492857...
    assert pos.collateral_usd == pytest.approx(33000.0, rel=1e-6)
    assert pos.debt_usd == pytest.approx(21000.0, rel=1e-6)
    assert pos.weighted_lt == pytest.approx(0.95, rel=1e-6)
    assert pos.health_factor == pytest.approx((33000.0 * 0.95) / 21000.0, rel=1e-6)
    assert "wstETH" in pos.liquidation_price_by_asset


def test_compound_v3_collateral_and_absorb() -> None:
    adapter = CompoundV3Adapter()
    prices = {"ETH": 2000.0, "USDC": 1.0}
    raw = {
        "chain_id": 1,
        "market_id": "compound_v3_usdc",
        "wallet_address": "0xdef",
        "base_symbol": "USDC",
        "base_decimals": 6,
        "borrow_balance": str(10_000 * 10**6),
        "collaterals": [
            {
                "symbol": "ETH",
                "decimals": 18,
                "balance": str(10 * 10**18),
                "liquidate_collateral_factor": "0.85",
                "liquidation_factor": 0.93,
            }
        ],
    }
    pos = adapter.to_position(raw, prices)
    assert pos.collateral_usd == pytest.approx(20000.0, rel=1e-6)
    assert pos.debt_usd == pytest.approx(10000.0, rel=1e-6)
    assert pos.health_factor == pytest.approx(1.7, rel=1e-6)
    assert pos.close_factor == 1.0
    assert pos.liquidation_bonus == pytest.approx(0.08, rel=1e-6)


def test_maker_vault_and_clipper() -> None:
    adapter = MakerAdapter()
    prices = {"ETH": 2000.0}
    raw = {
        "chain_id": 1,
        "ilk": "ETH-A",
        "wallet_address": "0x123",
        "collateral_symbol": "ETH",
        "ink": str(10 * 10**18),
        "art": str(10_000 * 10**18),
        "rate": str(int(1.05 * 10**27)),
        "liquidation_ratio": "1.45",
        "chop": 1.13,
    }
    pos = adapter.to_position(raw, prices)
    # Col = 20,000, Debt = 10,500, LT = 1/1.45
    expected_lt = 1.0 / 1.45
    assert pos.collateral_usd == pytest.approx(20000.0, rel=1e-6)
    assert pos.debt_usd == pytest.approx(10500.0, rel=1e-6)
    assert pos.weighted_lt == pytest.approx(expected_lt, rel=1e-6)
    assert pos.health_factor == pytest.approx((20000.0 * expected_lt) / 10500.0, rel=1e-6)
    assert pos.liquidation_bonus == pytest.approx(0.13, rel=1e-6)


def test_morpho_blue_lltv_and_shares() -> None:
    adapter = MorphoBlueAdapter()
    prices = {"wstETH": 3000.0, "USDC": 1.0}
    raw = {
        "chain_id": 1,
        "market_id": "morpho_wsteth_usdc",
        "wallet_address": "0x456",
        "collateral_symbol": "wstETH",
        "loan_symbol": "USDC",
        "collateral_decimals": 18,
        "loan_decimals": 6,
        "collateral": str(10 * 10**18),
        "borrow_shares": str(20_000 * 10**6),
        "total_borrow_assets": str(20_000 * 10**6),
        "total_borrow_shares": str(20_000 * 10**6),
        "lltv": "0.86",
    }
    pos = adapter.to_position(raw, prices)
    assert pos.collateral_usd == pytest.approx(30000.0, rel=1e-5)
    assert pos.debt_usd == pytest.approx(20000.0, rel=1e-3)
    assert pos.health_factor == pytest.approx((30000.0 * 0.86) / 20000.0, rel=1e-3)


def test_unknown_adapter_raises() -> None:
    with pytest.raises(ValueError):
        get_adapter("unknown_protocol")

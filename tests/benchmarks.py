"""Latency benchmarks for hot, warm, and cold paths at 50,000 positions."""

import time

import numpy as np

from risk_engine.adapters import AaveV3Adapter
from risk_engine.adapters.base import Position
from risk_engine.models.cascade import DexPoolConfig, run_cascade_simulation
from risk_engine.models.composite import compute_composite_score
from risk_engine.models.concentration import compute_concentration_metrics
from risk_engine.models.health_factor import compute_hf_trajectory


def _make_positions(n: int) -> list[Position]:
    rng = np.random.default_rng(42)
    hfs = np.clip(rng.normal(1.6, 0.4, size=n), 0.95, 4.0)
    cols = rng.lognormal(10.0, 1.2, size=n)
    return [
        Position(
            chain_id=1,
            protocol_id="aave_v3",
            market_id="aave_v3_core",
            wallet_address=f"0x{i:040x}",
            collateral_usd=float(cols[i]),
            debt_usd=float(cols[i] * 0.825 / hfs[i]),
            weighted_lt=0.825,
            health_factor=float(hfs[i]),
            collaterals_usd={"ETH": float(cols[i])},
            debts_usd={"USDC": float(cols[i] * 0.825 / hfs[i])},
            asset_lt={"ETH": 0.825},
        )
        for i in range(n)
    ]


def run_benchmarks() -> dict[str, float]:
    # 1. Hot path (single event adapter + trajectory)
    adapter = AaveV3Adapter()
    raw = {
        "chain_id": 1,
        "wallet_address": "0x1",
        "reserves": [
            {
                "symbol": "ETH",
                "decimals": 18,
                "scaled_atoken_balance": str(10 * 10**18),
                "liquidity_index": str(10**27),
                "scaled_variable_debt": str(5 * 10**18),
                "variable_borrow_index": str(10**27),
                "liquidation_threshold": "0.825",
            }
        ],
    }
    t0 = time.perf_counter()
    for _ in range(100):
        adapter.to_position(raw, {"ETH": 2500.0})
    hot_ms = ((time.perf_counter() - t0) / 100.0) * 1000.0

    # 2. Warm path (50k positions concentration + composite + trajectory)
    positions = _make_positions(50_000)
    t1 = time.perf_counter()
    conc = compute_concentration_metrics(positions)
    compute_hf_trajectory([0.0, 1.0, 2.0, 3.0], [1.5, 1.45, 1.4, 1.35])
    compute_composite_score(10.0, 65.0, conc.hhi, 5.0, 4.0)
    warm_s = time.perf_counter() - t1

    # 3. Cold path (50k positions cascade simulation)
    t2 = time.perf_counter()
    run_cascade_simulation(
        positions,
        {"ETH": 2500.0, "USDC": 1.0},
        {"ETH": -0.25},
        {"ETH": DexPoolConfig(symbol="ETH", depth_usd=45_000_000.0)},
    )
    cold_s = time.perf_counter() - t2

    return {"hot_ms": hot_ms, "warm_s": warm_s, "cold_s": cold_s}


if __name__ == "__main__":
    res = run_benchmarks()
    print(f"HOT={res['hot_ms']:.3f}ms (<3000ms) | WARM={res['warm_s']:.3f}s (<15s) | COLD={res['cold_s']:.3f}s (<5s)")

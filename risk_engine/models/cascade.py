"""Liquidation Cascade Simulator with AMM & Curve price impact feedback.

Termination & Monotonicity Guarantees:
    - Price impact f(sell_usd, depth_usd) is strictly non-decreasing and bounded in [0, 0.95).
    - Prices can only move downward (or stay equal) across cascade rounds.
    - Loop terminates when:
        (a) no new positions are liquidated, OR
        (b) max_price_change < convergence_tolerance, OR
        (c) iteration == max_iterations.
"""

from collections.abc import Sequence
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field

from risk_engine.adapters.base import Position


class DexPoolConfig(BaseModel):
    symbol: str
    curve_type: Literal["uniswap_v2", "uniswap_v3", "curve"] = "uniswap_v2"
    depth_usd: float = Field(gt=0.0, default=50_000_000.0)
    amplification: float = Field(gt=0.0, default=100.0)  # Curve A factor


class CascadeRound(BaseModel):
    round_num: int
    newly_liquidated_count: int
    liquidated_debt_usd: float
    seized_collateral_usd: float
    dex_sell_volume_usd: float
    bad_debt_usd: float
    max_price_drop_pct: float
    asset_prices: dict[str, float]


class CascadeResult(BaseModel):
    initial_shocks_pct: dict[str, float]
    rounds: list[CascadeRound]
    total_liquidated_positions: int
    total_liquidated_usd: float
    total_bad_debt_usd: float
    protocol_insolvency_flag: bool
    converged: bool
    iterations: int
    summary_text: str


# Historical and standard shock presets (percentage drops as negative floats, e.g. -0.20 = -20%)
CASCADE_PRESETS: dict[str, dict[str, float]] = {
    "drop_10": {"ETH": -0.10, "WBTC": -0.10, "wstETH": -0.10, "CRV": -0.12},
    "drop_20": {"ETH": -0.20, "WBTC": -0.20, "wstETH": -0.21, "CRV": -0.25},
    "drop_30": {"ETH": -0.30, "WBTC": -0.30, "wstETH": -0.32, "CRV": -0.38},
    "drop_50": {"ETH": -0.50, "WBTC": -0.48, "wstETH": -0.52, "CRV": -0.60},
    "black_thursday_2020": {"ETH": -0.45, "WBTC": -0.40, "wstETH": -0.45, "CRV": -0.50},
    "nov_2022_crv": {"ETH": -0.15, "WBTC": -0.12, "wstETH": -0.16, "CRV": -0.55},
    "aug_2024_drop": {"ETH": -0.24, "WBTC": -0.18, "wstETH": -0.25, "CRV": -0.30},
}


def compute_dex_price_impact(
    sell_usd: float,
    pool: DexPoolConfig,
) -> float:
    """Monotonic price impact fraction in [0.0, 0.95) for selling `sell_usd` into DEX pool.

    - uniswap_v2: constant-product impact = sell / (depth + sell)
    - uniswap_v3: concentrated liquidity approx = sell / (1.8 * depth + sell)
    - curve: dampened StableSwap impact = sell / (depth * (1 + log10(A)) + sell)
    """
    if sell_usd <= 0.0:
        return 0.0
    if pool.curve_type == "uniswap_v2":
        raw = sell_usd / (pool.depth_usd + sell_usd)
    elif pool.curve_type == "uniswap_v3":
        raw = sell_usd / (1.8 * pool.depth_usd + sell_usd)
    else:
        damp = 1.0 + float(np.log10(max(1.0, pool.amplification)))
        effective_depth = pool.depth_usd * damp
        raw = sell_usd / (effective_depth + sell_usd)
    return min(0.95, max(0.0, raw))


def run_cascade_simulation(
    positions: Sequence[Position],
    base_prices: dict[str, float],
    shocks_pct: dict[str, float],
    pools: dict[str, DexPoolConfig] | None = None,
    max_iterations: int = 15,
    convergence_tolerance: float = 0.001,
) -> CascadeResult:
    """Run iterative liquidation cascade simulation with DEX price-impact feedback."""
    pool_map = pools or {}
    current_prices: dict[str, float] = {}
    for sym, p in base_prices.items():
        shock = shocks_pct.get(sym, 0.0)
        # Clamp shock to [-0.95, 0.0] for downward stress testing
        shock_clamped = min(0.0, max(-0.95, shock))
        current_prices[sym] = max(1e-6, p * (1.0 + shock_clamped))

    # Track remaining debt/collateral per position index
    n = len(positions)
    rem_debt = np.array([p.debt_usd for p in positions], dtype=np.float64)
    # Copy asset-level USD scaled to initial shock
    pos_col_usd: list[dict[str, float]] = []
    for pos in positions:
        scaled_cols: dict[str, float] = {}
        for sym, usd in pos.collaterals_usd.items():
            base_p = base_prices.get(sym, 1.0)
            ratio = current_prices.get(sym, base_p) / base_p if base_p > 0 else 1.0
            scaled_cols[sym] = usd * ratio
        pos_col_usd.append(scaled_cols)

    rounds: list[CascadeRound] = []
    total_liq_usd = 0.0
    total_bad_debt = 0.0
    total_liq_count = 0
    converged = False
    liquidated_mask = np.zeros(n, dtype=bool)

    for rnd in range(1, max_iterations + 1):
        sell_by_asset: dict[str, float] = {}
        rnd_liq_count = 0
        rnd_liq_debt = 0.0
        rnd_seized_col = 0.0
        rnd_bad_debt = 0.0

        for idx, pos in enumerate(positions):
            if rem_debt[idx] <= 1e-6 or liquidated_mask[idx]:
                continue
            cols = pos_col_usd[idx]
            total_col = sum(cols.values())
            weighted_col = sum(usd * pos.asset_lt.get(sym, pos.weighted_lt) for sym, usd in cols.items())
            hf = weighted_col / rem_debt[idx] if rem_debt[idx] > 0 else 999.0

            if hf < 1.0:
                liquidated_mask[idx] = True
                rnd_liq_count += 1
                # Aave v3 close factor escalates to 100% when HF drops below 0.95
                effective_cf = 1.0 if hf < 0.95 else pos.close_factor
                debt_to_cover = rem_debt[idx] * effective_cf
                seized_needed = debt_to_cover * (1.0 + pos.liquidation_bonus)

                if seized_needed > total_col:
                    # Bad debt occurs when collateral cannot cover debt + bonus
                    actual_seized = total_col
                    covered_debt = total_col / (1.0 + pos.liquidation_bonus)
                    bad_debt = max(0.0, rem_debt[idx] - covered_debt)
                    rnd_bad_debt += bad_debt
                    rem_debt[idx] = 0.0
                else:
                    actual_seized = seized_needed
                    rem_debt[idx] -= debt_to_cover

                rnd_liq_debt += debt_to_cover
                rnd_seized_col += actual_seized

                # Liquidator sells seized collateral proportionally into DEX pools
                if total_col > 0:
                    for sym, usd in cols.items():
                        share = usd / total_col
                        sell_amt = actual_seized * share
                        sell_by_asset[sym] = sell_by_asset.get(sym, 0.0) + sell_amt
                        cols[sym] = max(0.0, usd - sell_amt)

        rnd_sell_vol = sum(sell_by_asset.values())
        total_liq_count += rnd_liq_count
        total_liq_usd += rnd_liq_debt
        total_bad_debt += rnd_bad_debt

        # Apply monotonic DEX price impact
        max_drop = 0.0
        new_prices = dict(current_prices)
        for sym, sell_usd in sell_by_asset.items():
            if sym not in new_prices or sell_usd <= 0:
                continue
            pool = pool_map.get(sym, DexPoolConfig(symbol=sym))
            impact = compute_dex_price_impact(sell_usd, pool)
            if impact > max_drop:
                max_drop = impact
            new_prices[sym] = max(1e-6, current_prices[sym] * (1.0 - impact))

        # Rescale remaining positions' collateral USD to new prices
        for idx in range(n):
            if rem_debt[idx] <= 1e-6:
                continue
            for sym in list(pos_col_usd[idx].keys()):
                old_p = current_prices.get(sym, 1.0)
                new_p = new_prices.get(sym, old_p)
                if old_p > 0:
                    pos_col_usd[idx][sym] *= new_p / old_p

        current_prices = new_prices
        rounds.append(
            CascadeRound(
                round_num=rnd,
                newly_liquidated_count=rnd_liq_count,
                liquidated_debt_usd=round(rnd_liq_debt, 2),
                seized_collateral_usd=round(rnd_seized_col, 2),
                dex_sell_volume_usd=round(rnd_sell_vol, 2),
                bad_debt_usd=round(rnd_bad_debt, 2),
                max_price_drop_pct=round(max_drop * 100.0, 4),
                asset_prices={k: round(v, 4) for k, v in current_prices.items()},
            )
        )

        if rnd_liq_count == 0 or max_drop < convergence_tolerance:
            converged = True
            break

    total_system_debt = sum(p.debt_usd for p in positions)
    insolvency = total_bad_debt > max(100_000.0, 0.01 * total_system_debt)

    shock_desc = ", ".join(f"{k} {v*100:.0f}%" for k, v in shocks_pct.items())
    summary = (
        f"A {shock_desc} shock would liquidate ~${total_liq_usd / 1e6:.2f}M across "
        f"{total_liq_count} positions and create ~${total_bad_debt:,.0f} of bad debt."
    )

    return CascadeResult(
        initial_shocks_pct=shocks_pct,
        rounds=rounds,
        total_liquidated_positions=total_liq_count,
        total_liquidated_usd=round(total_liq_usd, 2),
        total_bad_debt_usd=round(total_bad_debt, 2),
        protocol_insolvency_flag=insolvency,
        converged=converged,
        iterations=len(rounds),
        summary_text=summary,
    )

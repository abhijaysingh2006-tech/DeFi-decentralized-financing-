"""Health Factor Trajectory & Risk Tier classification model.

Formulas:
    HF = sum(collateral_i * LT_i) / debt
    Rolling OLS slope: dHF/dt = cov(t, HF) / var(t)  [units: HF / hour]
    Estimated time-to-liquidation (TTL):
        TTL = (HF - 1.0) / (-slope)  when slope < 0 and HF > 1.0
        TTL = 0.0                    when HF <= 1.0
        TTL = None                   when slope >= 0
"""

from collections.abc import Sequence
from typing import Literal

import numpy as np
from pydantic import BaseModel

RiskTier = Literal["Safe", "Watch", "Danger", "Critical"]
INF_HF = 999.0


class TierThresholds(BaseModel):
    safe: float = 1.5
    watch: float = 1.2
    danger: float = 1.05


class TrajectoryResult(BaseModel):
    health_factor: float
    slope_per_hour: float
    estimated_ttl_hours: float | None
    risk_tier: RiskTier
    trend: Literal["improving", "stable", "deteriorating"]


class WatchlistItem(BaseModel):
    chain_id: int
    protocol_id: str
    market_id: str
    wallet_address: str
    health_factor: float
    debt_usd: float
    collateral_usd: float
    slope_per_hour: float
    estimated_ttl_hours: float | None
    risk_tier: RiskTier


def compute_health_factor(
    collaterals_usd: dict[str, float],
    asset_lt: dict[str, float],
    debt_usd: float,
) -> float:
    """Compute canonical Health Factor = sum(C_i * LT_i) / debt."""
    if debt_usd <= 0.0:
        return INF_HF
    weighted = sum(
        max(0.0, usd) * min(1.0, max(0.0, asset_lt.get(sym, 0.0)))
        for sym, usd in collaterals_usd.items()
    )
    return min(INF_HF, max(0.0, weighted / debt_usd))


def classify_risk_tier(
    hf: float,
    thresholds: TierThresholds | None = None,
) -> RiskTier:
    """Classify Health Factor into Safe / Watch / Danger / Critical."""
    t = thresholds or TierThresholds()
    if hf >= t.safe:
        return "Safe"
    if hf >= t.watch:
        return "Watch"
    if hf >= t.danger:
        return "Danger"
    return "Critical"


def compute_hf_trajectory(
    timestamps_hours: Sequence[float],
    hf_values: Sequence[float],
    current_hf: float | None = None,
    thresholds: TierThresholds | None = None,
) -> TrajectoryResult:
    """Compute rolling OLS slope dHF/dt and estimated time-to-liquidation."""
    if len(timestamps_hours) != len(hf_values):
        raise ValueError("timestamps_hours and hf_values must have equal length")

    hf_now = float(current_hf if current_hf is not None else (hf_values[-1] if hf_values else INF_HF))
    tier = classify_risk_tier(hf_now, thresholds)

    ttl: float | None = None
    if len(timestamps_hours) < 2:
        ttl = 0.0 if hf_now <= 1.0 else None
        return TrajectoryResult(
            health_factor=hf_now,
            slope_per_hour=0.0,
            estimated_ttl_hours=ttl,
            risk_tier=tier,
            trend="stable",
        )

    t_arr = np.asarray(timestamps_hours, dtype=np.float64)
    y_arr = np.asarray(hf_values, dtype=np.float64)
    t_mean = float(np.mean(t_arr))
    y_mean = float(np.mean(y_arr))
    dt = t_arr - t_mean
    var_t = float(np.dot(dt, dt))

    slope = 0.0 if var_t <= 1e-12 else float(np.dot(dt, y_arr - y_mean) / var_t)

    if hf_now <= 1.0:
        ttl = 0.0
    elif slope < -1e-9:
        ttl = (hf_now - 1.0) / (-slope)
    else:
        ttl = None

    if slope < -0.005:
        trend: Literal["improving", "stable", "deteriorating"] = "deteriorating"
    elif slope > 0.005:
        trend = "improving"
    else:
        trend = "stable"

    return TrajectoryResult(
        health_factor=hf_now,
        slope_per_hour=slope,
        estimated_ttl_hours=ttl,
        risk_tier=tier,
        trend=trend,
    )


def rank_watchlist(
    items: Sequence[WatchlistItem],
    limit: int = 50,
) -> list[WatchlistItem]:
    """Rank positions by urgency: lowest HF first, then shortest TTL, then largest debt."""
    return sorted(
        items,
        key=lambda x: (
            x.health_factor,
            x.estimated_ttl_hours if x.estimated_ttl_hours is not None else 1e9,
            -x.debt_usd,
        ),
    )[:limit]

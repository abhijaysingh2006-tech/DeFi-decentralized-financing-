"""Risk engine mathematical models."""

from risk_engine.models.cascade import (
    CASCADE_PRESETS,
    CascadeResult,
    CascadeRound,
    DexPoolConfig,
    compute_dex_price_impact,
    run_cascade_simulation,
)
from risk_engine.models.composite import (
    CompositeScoreResult,
    ScoreComponent,
    ScoreWeights,
    compute_composite_score,
)
from risk_engine.models.concentration import ConcentrationResult, compute_concentration_metrics
from risk_engine.models.health_factor import (
    RiskTier,
    TierThresholds,
    TrajectoryResult,
    WatchlistItem,
    classify_risk_tier,
    compute_health_factor,
    compute_hf_trajectory,
    rank_watchlist,
)
from risk_engine.models.oracle_health import (
    OracleFeedConfig,
    OracleHealthResult,
    OracleObservation,
    evaluate_oracle_health,
)

__all__ = [
    "CASCADE_PRESETS",
    "CascadeResult",
    "CascadeRound",
    "CompositeScoreResult",
    "ConcentrationResult",
    "DexPoolConfig",
    "OracleFeedConfig",
    "OracleHealthResult",
    "OracleObservation",
    "RiskTier",
    "ScoreComponent",
    "ScoreWeights",
    "TierThresholds",
    "TrajectoryResult",
    "WatchlistItem",
    "classify_risk_tier",
    "compute_composite_score",
    "compute_concentration_metrics",
    "compute_dex_price_impact",
    "compute_health_factor",
    "compute_hf_trajectory",
    "evaluate_oracle_health",
    "rank_watchlist",
    "run_cascade_simulation",
]

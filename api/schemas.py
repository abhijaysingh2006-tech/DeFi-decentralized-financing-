"""Pydantic v2 API response schemas with as_of and data_freshness_seconds."""

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class FreshnessResponse(BaseModel):
    as_of: datetime = Field(default_factory=lambda: datetime.now(UTC))
    data_freshness_seconds: float = Field(ge=0.0, default=0.0)
    data_source: str = "demo"


class HeatmapCell(BaseModel):
    metric: str
    label: str
    score: float
    status: str
    tooltip: str


class HeatmapRow(BaseModel):
    chain_id: int
    protocol_id: str
    protocol_name: str
    market_id: str
    composite_score: float
    status: str
    total_collateral_usd: float
    total_debt_usd: float
    cells: list[HeatmapCell]


class HeatmapResponse(FreshnessResponse):
    data_mode: str
    overall_score: float
    overall_status: str
    headline: str
    coverage_note: str = "Synthetic demo dataset (2,000+ positions)"
    rows: list[HeatmapRow]


class ProtocolSummaryResponse(FreshnessResponse):
    chain_id: int
    protocol_id: str
    market_id: str
    total_collateral_usd: float
    total_debt_usd: float
    utilization_pct: float
    composite_score: float
    status: str
    score_breakdown: dict[str, Any]
    hhi: float
    top1_share: float
    top5_share: float
    top10_share: float
    contagion_exposure_usd: float
    near_liquidation_count: int
    position_count: int


class TrajectoryPoint(BaseModel):
    ts: datetime
    avg_hf: float
    min_hf: float
    sum_collateral_usd: float
    sum_debt_usd: float


class TrajectoriesResponse(FreshnessResponse):
    market_id: str
    points: list[TrajectoryPoint]


class PositionDetailResponse(FreshnessResponse):
    chain_id: int
    protocol_id: str
    market_id: str
    wallet_address: str
    collateral_usd: float
    debt_usd: float
    weighted_lt: float
    health_factor: float
    hf_slope_per_hour: float
    estimated_ttl_hours: float | None
    risk_tier: str
    liquidation_prices: dict[str, float]
    collaterals: dict[str, float]
    debts: dict[str, float]
    trajectory: list[dict[str, Any]]


class PositionListResponse(FreshnessResponse):
    total: int
    items: list[dict[str, Any]]


class CascadeSimulationRequest(BaseModel):
    shocks_pct: dict[str, float] = Field(
        default_factory=lambda: {"ETH": -0.20, "WBTC": -0.20, "wstETH": -0.20, "CRV": -0.25}
    )
    preset: str | None = None
    protocol_id: str | None = None
    dex_depth_multiplier: float = Field(default=1.0, gt=0.1, le=5.0)


class CascadeJobResponse(FreshnessResponse):
    job_id: str
    status: Literal["pending", "running", "completed", "failed"]
    result: dict[str, Any] | None = None


class OracleDeviationsResponse(FreshnessResponse):
    feeds: list[dict[str, Any]]


class AlertRuleCreate(BaseModel):
    name: str = Field(min_length=2, max_length=128)
    metric: str
    operator: Literal["lt", "lte", "gt", "gte", "eq"]
    threshold: float
    clear_threshold: float
    severity: Literal["info", "warning", "critical"]
    scope_type: Literal["protocol", "market", "wallet"]
    scope_value: str = "*"
    channels: list[str] = Field(default_factory=lambda: ["in_app"])
    enabled: bool = True


class AlertRulePatch(BaseModel):
    name: str | None = None
    threshold: float | None = None
    clear_threshold: float | None = None
    severity: Literal["info", "warning", "critical"] | None = None
    channels: list[str] | None = None
    enabled: bool | None = None


class AlertRulesResponse(FreshnessResponse):
    rules: list[dict[str, Any]]


class AlertsResponse(FreshnessResponse):
    alerts: list[dict[str, Any]]


class HealthResponse(FreshnessResponse):
    status: str
    data_mode: str
    db_ok: bool
    redis_ok: bool

"""Oracle Health & Manipulation Detection model.

Formulas:
    staleness_seconds = max(0, now - updated_at)
    delta_twap = abs(spot_price - twap_price) / twap_price
    delta_dex  = abs(spot_price - dex_price) / dex_price
    severity (0..100):
        + up to 45 pts for staleness ratio (staleness / heartbeat)
        + up to 35 pts for deviation ratio (max(delta_twap, delta_dex) / deviation_threshold)
        + 40 pts if L2 sequencer is down or within grace period
        + 25 pts if manipulation_suspected (persistent spread >= N ticks & thin DEX depth)
        clamped to [0, 100].
"""

from pydantic import BaseModel, Field


class OracleFeedConfig(BaseModel):
    chain_id: int
    feed_id: str
    symbol: str
    heartbeat_seconds: int = Field(gt=0, default=3600)
    deviation_threshold: float = Field(gt=0.0, default=0.01)
    decimals: int = 8
    thin_dex_depth_usd: float = 2_000_000.0
    persistence_ticks_threshold: int = 3
    sequencer_grace_period_seconds: int = 3600


class OracleObservation(BaseModel):
    spot_price: float = Field(gt=0.0)
    twap_price: float = Field(gt=0.0)
    dex_price: float = Field(gt=0.0)
    dex_depth_usd: float = Field(ge=0.0)
    staleness_seconds: float = Field(ge=0.0)
    l2_sequencer_up: bool = True
    sequencer_uptime_seconds: float = 999999.0
    previous_spread_ticks: int = 0


class OracleHealthResult(BaseModel):
    chain_id: int
    feed_id: str
    symbol: str
    staleness_seconds: float
    is_stale: bool
    delta_twap_pct: float
    delta_dex_pct: float
    deviation_pct: float
    l2_sequencer_ok: bool
    persisted_spread_ticks: int
    manipulation_suspected: bool
    severity: float = Field(ge=0.0, le=100.0)
    status: str


def evaluate_oracle_health(
    config: OracleFeedConfig,
    obs: OracleObservation,
) -> OracleHealthResult:
    """Evaluate oracle feed staleness, deviation, L2 sequencer, and manipulation risk."""
    delta_twap = abs(obs.spot_price - obs.twap_price) / obs.twap_price
    delta_dex = abs(obs.spot_price - obs.dex_price) / obs.dex_price
    max_dev = max(delta_twap, delta_dex)

    staleness_ratio = obs.staleness_seconds / config.heartbeat_seconds
    is_stale = obs.staleness_seconds > config.heartbeat_seconds

    l2_ok = obs.l2_sequencer_up and (
        obs.sequencer_uptime_seconds >= config.sequencer_grace_period_seconds
    )

    spread_persisted = delta_dex > config.deviation_threshold
    persisted_ticks = (obs.previous_spread_ticks + 1) if spread_persisted else 0
    thin_dex = obs.dex_depth_usd < config.thin_dex_depth_usd
    manipulation = (
        persisted_ticks >= config.persistence_ticks_threshold and thin_dex
    )

    # Severity scoring (0-100)
    staleness_pts = min(45.0, staleness_ratio * 25.0) if staleness_ratio > 0.5 else 0.0
    dev_ratio = max_dev / config.deviation_threshold
    dev_pts = min(35.0, dev_ratio * 15.0) if dev_ratio > 0.5 else 0.0
    seq_pts = 0.0 if l2_ok else 40.0
    manip_pts = 25.0 if manipulation else 0.0

    severity = min(100.0, max(0.0, staleness_pts + dev_pts + seq_pts + manip_pts))

    if severity >= 75.0:
        status = "Critical"
    elif severity >= 45.0:
        status = "Danger"
    elif severity >= 20.0:
        status = "Watch"
    else:
        status = "Safe"

    return OracleHealthResult(
        chain_id=config.chain_id,
        feed_id=config.feed_id,
        symbol=config.symbol,
        staleness_seconds=obs.staleness_seconds,
        is_stale=is_stale,
        delta_twap_pct=delta_twap * 100.0,
        delta_dex_pct=delta_dex * 100.0,
        deviation_pct=max_dev * 100.0,
        l2_sequencer_ok=l2_ok,
        persisted_spread_ticks=persisted_ticks,
        manipulation_suspected=manipulation,
        severity=round(severity, 2),
        status=status,
    )

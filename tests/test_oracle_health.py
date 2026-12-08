"""Golden tests for Oracle Health & manipulation detection."""

from risk_engine.models.oracle_health import (
    OracleFeedConfig,
    OracleObservation,
    evaluate_oracle_health,
)


def test_oracle_healthy_feed() -> None:
    cfg = OracleFeedConfig(chain_id=1, feed_id="ETH-USD", symbol="ETH", heartbeat_seconds=3600)
    obs = OracleObservation(
        spot_price=2500.0,
        twap_price=2498.0,
        dex_price=2501.0,
        dex_depth_usd=25_000_000.0,
        staleness_seconds=120.0,
    )
    res = evaluate_oracle_health(cfg, obs)
    assert not res.is_stale
    assert not res.manipulation_suspected
    assert res.severity < 20.0
    assert res.status == "Safe"


def test_oracle_manipulation_and_staleness() -> None:
    cfg = OracleFeedConfig(
        chain_id=1,
        feed_id="CRV-USD",
        symbol="CRV",
        heartbeat_seconds=3600,
        deviation_threshold=0.02,
        thin_dex_depth_usd=2_000_000.0,
        persistence_ticks_threshold=3,
    )
    obs = OracleObservation(
        spot_price=0.50,
        twap_price=0.55,
        dex_price=0.40,  # 25% spread vs spot
        dex_depth_usd=500_000.0,  # thin DEX
        staleness_seconds=4500.0,  # stale
        previous_spread_ticks=2,
    )
    res = evaluate_oracle_health(cfg, obs)
    assert res.is_stale
    assert res.persisted_spread_ticks == 3
    assert res.manipulation_suspected
    assert res.severity >= 75.0
    assert res.status == "Critical"

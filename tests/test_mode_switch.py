"""Tests for per-request Live <-> Demo mode isolation across API endpoints."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from api.main import create_app
from risk_engine.db import (
    AlertModel,
    Base,
    OracleFeedModel,
    PositionModel,
    ProtocolMetricModel,
)


@pytest.fixture()
def isolated_client(tmp_path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "mode_test.db"
    db_url = f"sqlite+aiosqlite:///{db_path}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    from risk_engine.config import get_settings

    get_settings.cache_clear()
    engine = create_async_engine(db_url)
    sf = async_sessionmaker(engine, expire_on_commit=False)

    async def _seed():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        now = datetime.now(UTC)
        async with sf() as session:
            session.add_all(
                [
                    ProtocolMetricModel(
                        chain_id=1,
                        protocol_id="aave_v3",
                        market_id="aave_v3_core",
                        data_source="demo",
                        total_collateral_usd=1_000_000.0,
                        total_debt_usd=500_000.0,
                        utilization_pct=50.0,
                        composite_score=22.0,
                        oracle_score=10.0,
                        liquidity_score=20.0,
                        concentration_score=15.0,
                        cascade_score=10.0,
                        near_liquidation_score=12.0,
                        score_breakdown={},
                        hhi=0.1,
                        top1_share=0.2,
                        top5_share=0.5,
                        top10_share=0.7,
                        contagion_exposure_usd=0.0,
                        near_liquidation_count=1,
                        position_count=10,
                        updated_at=now,
                    ),
                    ProtocolMetricModel(
                        chain_id=1,
                        protocol_id="aave_v3",
                        market_id="aave_v3_core",
                        data_source="live",
                        total_collateral_usd=9_000_000.0,
                        total_debt_usd=3_000_000.0,
                        utilization_pct=33.3,
                        composite_score=14.0,
                        oracle_score=5.0,
                        liquidity_score=12.0,
                        concentration_score=10.0,
                        cascade_score=8.0,
                        near_liquidation_score=4.0,
                        score_breakdown={},
                        hhi=0.05,
                        top1_share=0.1,
                        top5_share=0.3,
                        top10_share=0.5,
                        contagion_exposure_usd=0.0,
                        near_liquidation_count=0,
                        position_count=4,
                        updated_at=now,
                    ),
                    PositionModel(
                        chain_id=1,
                        protocol_id="aave_v3",
                        market_id="aave_v3_core",
                        wallet_address="0x" + "1" * 40,
                        data_source="demo",
                        collateral_usd=100_000.0,
                        debt_usd=70_000.0,
                        weighted_lt=0.825,
                        health_factor=1.18,
                        risk_tier="Watch",
                        collaterals={"ETH": 100_000.0},
                        debts={"USDC": 70_000.0},
                        last_block_number=0,
                        updated_at=now,
                    ),
                    PositionModel(
                        chain_id=1,
                        protocol_id="aave_v3",
                        market_id="aave_v3_core",
                        wallet_address="0x" + "2" * 40,
                        data_source="live",
                        collateral_usd=500_000.0,
                        debt_usd=100_000.0,
                        weighted_lt=0.825,
                        health_factor=4.12,
                        risk_tier="Safe",
                        collaterals={"ETH": 500_000.0},
                        debts={"USDC": 100_000.0},
                        last_block_number=26_593_855,
                        updated_at=now,
                    ),
                    OracleFeedModel(
                        chain_id=1,
                        feed_id="ETH-USD",
                        symbol="ETH",
                        data_source="demo",
                        spot_price=2500.0,
                        twap_price=2499.0,
                        dex_price=2501.0,
                        dex_depth_usd=45_000_000.0,
                        staleness_seconds=45.0,
                        deviation_pct=0.1,
                        severity=8.0,
                        updated_at=now,
                    ),
                    OracleFeedModel(
                        chain_id=1,
                        feed_id="ETH-USD",
                        symbol="ETH",
                        data_source="live",
                        spot_price=3100.0,
                        twap_price=3100.0,
                        dex_price=3100.0,
                        dex_depth_usd=35_000_000.0,
                        staleness_seconds=12.0,
                        deviation_pct=0.0,
                        severity=0.0,
                        updated_at=now,
                    ),
                    AlertModel(
                        rule_id=1,
                        scope_key="1:aave_v3:demo",
                        dedup_key="demo-alert-1",
                        severity="warning",
                        status="active",
                        message="Demo-only alert",
                        metric_value=1.18,
                        threshold=1.2,
                        data_source="demo",
                        created_at=now,
                        updated_at=now,
                    ),
                    AlertModel(
                        rule_id=1,
                        scope_key="1:aave_v3:live",
                        dedup_key="live-alert-1",
                        severity="critical",
                        status="active",
                        message="Live-only alert",
                        metric_value=1.02,
                        threshold=1.05,
                        data_source="live",
                        created_at=now,
                        updated_at=now,
                    ),
                ]
            )
            await session.commit()

    import asyncio

    asyncio.run(_seed())
    app = create_app()
    app.state.session_factory = sf
    app.state.redis = None
    with TestClient(app) as client:
        app.state.session_factory = sf
        app.state.redis = None
        yield client
    get_settings.cache_clear()


def test_per_request_mode_isolation_headers_and_query_params(isolated_client: TestClient) -> None:
    headers = {"X-API-Key": "dev-admin-key"}

    # Heatmap via header
    r_demo = isolated_client.get("/v1/protocols/heatmap", headers={**headers, "X-Data-Mode": "demo"})
    r_live = isolated_client.get("/v1/protocols/heatmap", headers={**headers, "X-Data-Mode": "live"})
    assert r_demo.status_code == 200 and r_live.status_code == 200
    assert r_demo.json()["data_source"] == "demo"
    assert r_live.json()["data_source"] == "live"
    assert r_demo.json()["rows"][0]["total_collateral_usd"] == 1_000_000.0
    assert r_live.json()["rows"][0]["total_collateral_usd"] == 9_000_000.0

    # Oracles via ?mode= fallback
    o_demo = isolated_client.get("/v1/oracles/deviations?mode=demo", headers=headers)
    o_live = isolated_client.get("/v1/oracles/deviations?mode=live", headers=headers)
    assert o_demo.json()["feeds"][0]["spot_price"] == 2500.0
    assert o_live.json()["feeds"][0]["spot_price"] == 3100.0

    # Alerts & Alert rules isolation
    a_demo = isolated_client.get("/v1/alerts", headers={**headers, "X-Data-Mode": "demo"}).json()
    a_live = isolated_client.get("/v1/alerts", headers={**headers, "X-Data-Mode": "live"}).json()
    assert [a["message"] for a in a_demo["alerts"]] == ["Demo-only alert"]
    assert [a["message"] for a in a_live["alerts"]] == ["Live-only alert"]

    isolated_client.post(
        "/v1/alert-rules",
        headers={**headers, "X-Data-Mode": "demo"},
        json={
            "name": "Demo Rule",
            "metric": "health_factor",
            "operator": "lt",
            "threshold": 1.15,
            "clear_threshold": 1.25,
            "severity": "warning",
            "scope_type": "wallet",
            "scope_value": "*",
            "channels": ["in_app"],
        },
    )
    assert len(isolated_client.get("/v1/alert-rules", headers={**headers, "X-Data-Mode": "demo"}).json()["rules"]) == 1
    assert len(isolated_client.get("/v1/alert-rules", headers={**headers, "X-Data-Mode": "live"}).json()["rules"]) == 0

    # Invalid mode rejected with 400
    bad = isolated_client.get("/v1/protocols/heatmap", headers={**headers, "X-Data-Mode": "invalid"})
    assert bad.status_code == 400


def test_mode_status_and_demo_crash_reset_do_not_touch_live(isolated_client: TestClient) -> None:
    headers = {"X-API-Key": "dev-admin-key"}
    ms = isolated_client.get("/v1/mode/status", headers=headers)
    assert ms.status_code == 200
    body = ms.json()
    assert body["demo"]["available"] is True
    assert body["demo"]["position_count"] == 1
    assert body["live"]["latest_block"] == 26_593_855

    # Demo crash mutates demo without touching live
    isolated_client.post("/v1/demo/crash", headers={**headers, "X-Data-Mode": "demo"}, json={"scenario": "instant_crash"})
    live_pos = isolated_client.get("/v1/protocols/aave_v3/positions", headers={**headers, "X-Data-Mode": "live"}).json()
    assert live_pos["items"][0]["collateral_usd"] == 500_000.0

    # Demo reset restores demo without touching live
    rst = isolated_client.post("/v1/demo/reset", headers={**headers, "X-Data-Mode": "demo"})
    assert rst.status_code == 200
    live_pos_after = isolated_client.get("/v1/protocols/aave_v3/positions", headers={**headers, "X-Data-Mode": "live"}).json()
    assert live_pos_after["items"][0]["collateral_usd"] == 500_000.0

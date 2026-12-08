"""API contract & auth tests using FastAPI TestClient and in-memory SQLite."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from api.main import create_app
from risk_engine.config import get_settings
from risk_engine.db import Base, PositionModel, ProtocolMetricModel


@pytest.fixture()
async def test_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATA_MODE", "demo")
    get_settings.cache_clear()
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with session_factory() as session:
        session.add(
            ProtocolMetricModel(
                chain_id=1,
                protocol_id="aave_v3",
                market_id="aave_v3_core",
                total_collateral_usd=1_000_000.0,
                total_debt_usd=500_000.0,
                utilization_pct=50.0,
                composite_score=22.5,
                oracle_score=10.0,
                liquidity_score=50.0,
                concentration_score=15.0,
                cascade_score=20.0,
                near_liquidation_score=12.0,
                score_breakdown={"headline": "Low risk", "status": "Safe", "components": []},
                hhi=0.05,
                top1_share=0.1,
                top5_share=0.3,
                top10_share=0.45,
                contagion_exposure_usd=100_000.0,
                near_liquidation_count=2,
                position_count=100,
            )
        )
        session.add(
            PositionModel(
                chain_id=1,
                protocol_id="aave_v3",
                market_id="aave_v3_core",
                wallet_address="0x0000000000000000000000000000000000000001",
                collateral_usd=100_000.0,
                debt_usd=60_000.0,
                weighted_lt=0.80,
                health_factor=1.3333,
                hf_slope_per_hour=0.0,
                risk_tier="Watch",
                liquidation_prices={"ETH": 1875.0},
                collaterals={"ETH": 100_000.0},
                debts={"USDC": 60_000.0},
                raw_state={},
                last_block_number=19500000,
            )
        )
        await session.commit()

    app = create_app()
    app.state.session_factory = session_factory
    app.state.redis = None
    with TestClient(app) as client:
        # Override lifespan-initialized state with our SQLite test DB
        app.state.session_factory = session_factory
        app.state.redis = None
        yield client
    await engine.dispose()


def test_auth_required(test_client: TestClient) -> None:
    resp = test_client.get("/v1/protocols/heatmap")
    assert resp.status_code == 401


def test_heatmap_and_freshness_fields(test_client: TestClient) -> None:
    resp = test_client.get("/v1/protocols/heatmap", headers={"X-API-Key": "dev-read-key"})
    assert resp.status_code == 200
    data = resp.json()
    assert "as_of" in data
    assert "data_freshness_seconds" in data
    assert len(data["rows"]) == 1
    assert data["rows"][0]["protocol_id"] == "aave_v3"


def test_read_key_cannot_create_rule(test_client: TestClient) -> None:
    resp = test_client.post(
        "/v1/alert-rules",
        headers={"X-API-Key": "dev-read-key"},
        json={
            "name": "Test",
            "metric": "health_factor",
            "operator": "lt",
            "threshold": 1.1,
            "clear_threshold": 1.2,
            "severity": "warning",
            "scope_type": "wallet",
        },
    )
    assert resp.status_code == 403


def test_wallet_summary_and_validation(test_client: TestClient) -> None:
    bad = test_client.get("/v1/wallets/invalid-addr/summary", headers={"X-API-Key": "dev-read-key"})
    assert bad.status_code == 422

    ok = test_client.get(
        "/v1/wallets/0x0000000000000000000000000000000000000001/summary",
        headers={"X-API-Key": "dev-read-key"},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert "as_of" in body
    assert "data_freshness_seconds" in body
    assert body["total_debt_usd"] == 60_000.0
    assert "eth_15_drop_at_risk" in body

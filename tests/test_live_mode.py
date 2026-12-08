"""Tests for Live Mode secret redaction and demo/live data_source isolation."""

import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from api.main import create_app
from risk_engine.config import get_settings
from risk_engine.db import Base, ProtocolMetricModel
from risk_engine.logging_config import RedactingFilter, redact_secrets


def test_python_log_redactor_masks_alchemy_and_query_keys() -> None:
    raw = "Connecting to https://eth-mainnet.g.alchemy.com/v2/alch_secret123456 and wss://eth-mainnet.g.alchemy.com/v2/alch_secret123456"
    redacted = redact_secrets(raw)
    assert "alch_secret123456" not in redacted
    assert "https://eth-mainnet.g.alchemy.com/v2/***" in redacted
    assert "wss://eth-mainnet.g.alchemy.com/v2/***" in redacted

    rec = logging.LogRecord("test", logging.INFO, "", 0, "URL=%s", ("https://eth-mainnet.g.alchemy.com/v2/secret999",), None)
    RedactingFilter().filter(rec)
    assert "secret999" not in str(rec.args)
    assert "https://eth-mainnet.g.alchemy.com/v2/***" in str(rec.args)


@pytest.mark.asyncio
async def test_mode_isolation_hides_demo_rows_in_live_mode(monkeypatch: pytest.MonkeyPatch) -> None:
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
                total_collateral_usd=100.0,
                total_debt_usd=50.0,
                utilization_pct=50.0,
                composite_score=10.0,
                oracle_score=5.0,
                liquidity_score=50.0,
                concentration_score=5.0,
                cascade_score=5.0,
                near_liquidation_score=5.0,
                score_breakdown={},
                hhi=0.01,
                top1_share=0.1,
                top5_share=0.2,
                top10_share=0.3,
                contagion_exposure_usd=0.0,
                near_liquidation_count=0,
                position_count=1,
                data_source="demo",
            )
        )
        await session.commit()

    monkeypatch.setenv("DATA_MODE", "live")
    get_settings.cache_clear()
    try:
        app = create_app()
        with TestClient(app) as client:
            app.state.session_factory = session_factory
            app.state.redis = None
            resp = client.get("/v1/protocols/heatmap", headers={"X-API-Key": "dev-read-key"})
            assert resp.status_code == 200
            data = resp.json()
            assert data["data_mode"] == "live"
            assert data["rows"] == []  # demo row must NEVER appear in live mode
    finally:
        monkeypatch.delenv("DATA_MODE", raising=False)
        get_settings.cache_clear()
        await engine.dispose()

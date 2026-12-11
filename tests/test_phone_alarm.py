"""Unit and mocked integration tests for Phone-Grade Alarm System (Telegram + ntfy + AlarmManager)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from alerter.adapters import NtfyAdapter, TelegramAdapter
from alerter.alarm_manager import AlarmManager
from alerter.channels import dispatch_with_retry
from alerter.security import (
    escape_telegram_html,
    sign_callback_token,
    validate_ntfy_topic,
    verify_callback_token,
)
from alerter.telegram_bot import (
    build_alert_keyboard,
    generate_alarm_wav_bytes,
    handle_telegram_update,
)
from risk_engine.config import get_settings
from risk_engine.db import AlarmStateModel, AlertModel, Base, ProtocolMetricModel


@pytest.fixture
async def db_session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with factory() as session:
        yield session
    await engine.dispose()


def test_ntfy_topic_validation():
    assert validate_ntfy_topic("")[0] is False
    assert validate_ntfy_topic("short")[0] is False
    assert validate_ntfy_topic("alerts")[0] is False
    assert validate_ntfy_topic("defi-alerts")[0] is False
    assert validate_ntfy_topic("defi-risk-9a8b7c6d5e4f")[0] is True


def test_callback_token_sign_verify_and_replay():
    secret = "unit-test-alarm-secret"
    tok = sign_callback_token("ack", 42, secret, ttl_seconds=600, extra="live")
    assert len(tok.encode("utf-8")) <= 64  # Fits Telegram 64-byte callback_data limit

    ok, parsed = verify_callback_token(tok, secret)
    assert ok is True
    assert parsed["action"] == "ack"
    assert parsed["alert_id"] == "42"
    assert parsed["extra"] == "live"

    # Replay must be rejected
    ok2, err2 = verify_callback_token(tok, secret)
    assert ok2 is False
    assert "replay" in err2["error"].lower()

    # Wrong secret must be rejected
    tok2 = sign_callback_token("s15", 42, secret, ttl_seconds=600, extra="demo")
    ok3, _ = verify_callback_token(tok2, "wrong-secret")
    assert ok3 is False


def test_generate_alarm_wav_bytes():
    wav = generate_alarm_wav_bytes(duration_sec=0.2)
    assert wav[:4] == b"RIFF"
    assert wav[8:12] == b"WAVE"
    assert len(wav) > 1000


def test_telegram_html_escaping():
    escaped = escape_telegram_html("<script>alert('xss')</script> & Aave")
    assert "<script>" not in escaped
    assert "&lt;script&gt;" in escaped
    assert "&amp;" in escaped


@pytest.mark.asyncio
async def test_alarm_manager_lifecycle_and_demo_cap(db_session: AsyncSession):
    mgr = AlarmManager()
    now = datetime.now(UTC)

    demo_alert = AlertModel(
        rule_id=1,
        scope_key="protocol:aave_v3",
        dedup_key="aave:critical",
        severity="critical",
        status="active",
        message="Demo critical alert",
        metric_value=95.0,
        threshold=80.0,
        data_source="demo",
        created_at=now,
        updated_at=now,
    )
    db_session.add(demo_alert)
    await db_session.commit()
    await db_session.refresh(demo_alert)

    state = await mgr.register_critical_alarm(db_session, demo_alert, interval_minutes=2, max_repeats=10, now=now)
    assert state.state == "NOTIFIED"
    assert state.max_repeats == 2  # Demo strictly capped at 2

    sent_calls: list[tuple[int, int, bool]] = []

    async def fake_send(alert, alarm, is_final_cap_notice=False):
        sent_calls.append((alert.id, alarm.repeat_count, is_final_cap_notice))

    # Repeat 1
    res1 = await mgr.process_due_repeats(db_session, fake_send, now=now + timedelta(minutes=2, seconds=5))
    assert len(res1) == 1
    assert res1[0]["action"] == "repeat"
    assert res1[0]["repeat_count"] == 1

    # Repeat 2 (hits cap -> EXPIRED + final cap notice)
    res2 = await mgr.process_due_repeats(db_session, fake_send, now=now + timedelta(minutes=4, seconds=10))
    assert len(res2) == 1
    assert res2[0]["action"] == "final_repeat"
    assert sent_calls[-1] == (demo_alert.id, 2, True)

    refreshed = await db_session.get(AlarmStateModel, demo_alert.id)
    assert refreshed is not None
    assert refreshed.state == "EXPIRED"
    assert refreshed.next_repeat_at is None


@pytest.mark.asyncio
async def test_ack_everywhere_stops_repeats_and_isolates_modes(db_session: AsyncSession):
    mgr = AlarmManager()
    now = datetime.now(UTC)

    live_alert = AlertModel(
        rule_id=1,
        scope_key="protocol:morpho",
        dedup_key="morpho:crit",
        severity="critical",
        status="active",
        message="Live critical alert",
        metric_value=90.0,
        threshold=80.0,
        data_source="live",
        created_at=now,
        updated_at=now,
    )
    db_session.add(live_alert)
    await db_session.commit()
    await db_session.refresh(live_alert)

    await mgr.register_critical_alarm(db_session, live_alert, interval_minutes=2, max_repeats=10, now=now)

    # Wrong mode ack must not touch live alert
    wrong = await mgr.acknowledge_alarm(db_session, live_alert.id, actor="tg:user", data_source="demo", now=now)
    assert wrong is None

    # Correct mode ack stops repeats immediately
    acked = await mgr.acknowledge_alarm(db_session, live_alert.id, actor="tg:abhijay", data_source="live", now=now)
    assert acked is not None
    assert acked.state == "ACKNOWLEDGED"
    assert acked.acknowledged_by == "tg:abhijay"
    assert acked.next_repeat_at is None

    sent: list[int] = []
    res = await mgr.process_due_repeats(
        db_session,
        lambda a, st, is_final_cap_notice=False: sent.append(a.id),
        now=now + timedelta(minutes=10),
    )
    assert res == []
    assert sent == []


@pytest.mark.asyncio
async def test_telegram_allowlist_commands_and_callback(db_session: AsyncSession, monkeypatch):
    monkeypatch.setenv("DATA_MODE", "demo")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "111222333")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("ALERT_TELEGRAM_BOT_TOKEN", "")
    get_settings.cache_clear()
    s = get_settings()
    monkeypatch.setattr(s, "telegram_bot_token", "")
    monkeypatch.setattr(s, "alert_telegram_bot_token", "")

    db_session.add(
        ProtocolMetricModel(
            chain_id=1,
            protocol_id="aave_v3",
            market_id="eth-main",
            composite_score=42.5,
            data_source="demo",
        )
    )
    alert = AlertModel(
        rule_id=1,
        scope_key="protocol:aave_v3",
        dedup_key="aave:test",
        severity="critical",
        status="active",
        message="Critical utilization spike",
        metric_value=96.0,
        threshold=85.0,
        data_source="demo",
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    db_session.add(alert)
    await db_session.commit()
    await db_session.refresh(alert)

    # Non-allowlisted chat must be ignored
    unauth = await handle_telegram_update(
        {"message": {"chat": {"id": 999999}, "text": "/status"}},
        db_session,
    )
    assert unauth["ignored"] is True
    assert unauth["reason"] == "unauthorized_chat"

    # Allowlisted /status command
    st = await handle_telegram_update(
        {"message": {"chat": {"id": 111222333}, "from": {"username": "tester"}, "text": "/status"}},
        db_session,
    )
    assert st["ok"] is True
    assert "42.5/100" in st["reply"]

    # Callback acknowledge via inline button
    kb = build_alert_keyboard(alert.id, "demo")
    ack_tok = kb["inline_keyboard"][0][0]["callback_data"]
    cb_res = await handle_telegram_update(
        {
            "callback_query": {
                "id": "cb1",
                "from": {"username": "abhijay"},
                "message": {"chat": {"id": 111222333}, "message_id": 77, "text": "Alert"},
                "data": ack_tok,
            }
        },
        db_session,
    )
    assert cb_res["ok"] is True
    assert cb_res["state"] == "ACKNOWLEDGED"


@pytest.mark.asyncio
async def test_mocked_telegram_and_ntfy_integration_isolation(monkeypatch):
    fake_tg_token = "999999999:" + "BB" + "FakeTestToken" + "0" * 20
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", fake_tg_token)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "111222333")
    monkeypatch.setenv("NTFY_TOPIC", "defi-risk-9a8b7c6d5e4f")
    monkeypatch.setenv("NTFY_SERVER", "https://ntfy.sh")
    get_settings.cache_clear()

    payload = {
        "alert_id": 101,
        "severity": "critical",
        "status": "active",
        "data_source": "live",
        "message": "Aave v3 health factor dropped below 1.05",
        "metric_value": 1.02,
        "threshold": 1.05,
        "timestamp": datetime.now(UTC).isoformat(),
    }

    posted_urls: list[str] = []

    class FakeResp:
        def __init__(self, status_code=200, data=None):
            self.status_code = status_code
            self._data = data or {"ok": True, "result": {"message_id": 55}}

        def json(self):
            return self._data

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

    async def fake_post(self, url, **kwargs):
        posted_urls.append(url)
        if "api.telegram.org" in url:
            raise RuntimeError("Simulated Telegram outage")
        return FakeResp(200)

    with patch("httpx.AsyncClient.post", new=fake_post):
        ok_tg, _, err_tg = await dispatch_with_retry("telegram", payload, max_attempts=1)
        ok_ntfy, _, err_ntfy = await dispatch_with_retry("ntfy", payload, max_attempts=1)

    assert ok_tg is False
    assert err_tg is not None
    # Telegram failure must NOT block ntfy
    assert ok_ntfy is True
    assert err_ntfy is None
    assert any("ntfy.sh/defi-risk-9a8b7c6d5e4f" in u for u in posted_urls)

    # Verify NtfyAdapter headers directly
    adapter = NtfyAdapter()
    assert adapter.validate_config()[0] is True
    tg_adapter = TelegramAdapter()
    assert tg_adapter.validate_config()[0] is True

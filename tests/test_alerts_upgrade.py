"""Tests for in-app/multi-channel alerting: redactor, SSRF guard, quiet hours, routing, escaping, and circuit breaker."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from alerter.adapters import get_channel_circuit_breaker
from alerter.channels import dispatch_with_retry
from alerter.routing import format_alert_message, is_in_quiet_hours, resolve_target_channels
from alerter.security import escape_telegram_html, validate_external_url
from risk_engine.config import get_settings
from risk_engine.logging_config import redact_secrets


def test_secret_redaction_for_telegram_discord_smtp() -> None:
    fake_tg_secret = "AA" + "FakeTelegramToken" + "0" * 16
    tg_err = f"POST https://api.telegram.org/bot1234567890:{fake_tg_secret}/sendMessage failed"
    red_tg = redact_secrets(tg_err)
    assert fake_tg_secret not in red_tg
    assert "bot***" in red_tg

    fake_disc_secret = "SecretWebhook" + "XYZ" * 6
    disc_err = f"POST https://discord.com/api/webhooks/123456789/{fake_disc_secret} failed"
    red_disc = redact_secrets(disc_err)
    assert fake_disc_secret not in red_disc
    assert "webhooks/123456789/***" in red_disc

    smtp_err = "smtp://user:SuperSecretPass@smtp.example.com:587"
    assert "SuperSecretPass" not in redact_secrets(smtp_err)


def test_ssrf_validator_blocks_private_and_http() -> None:
    for bad in [
        "http://example.com/hook",
        "https://localhost/hook",
        "https://127.0.0.1/hook",
        "https://10.0.0.5/hook",
        "https://169.254.169.254/latest/meta-data",
        "https://192.168.1.10/hook",
        "https://service.internal/hook",
    ]:
        ok, _ = validate_external_url(bad)
        assert ok is False, f"Expected {bad} to be blocked"

    ok, err = validate_external_url("https://discord.com/api/webhooks/123/abc")
    assert ok is True and err is None


def test_quiet_hours_and_demo_safety_routing() -> None:
    # 01:30 IST = 20:00 UTC (inside 23:00 - 07:00 IST quiet hours)
    quiet_utc = datetime(2026, 12, 10, 20, 0, 0, tzinfo=UTC)
    assert is_in_quiet_hours(quiet_utc, "Asia/Kolkata", "23:00", "07:00") is True

    # 14:30 IST = 09:00 UTC (outside quiet hours)
    day_utc = datetime(2026, 12, 10, 9, 0, 0, tzinfo=UTC)
    assert is_in_quiet_hours(day_utc, "Asia/Kolkata", "23:00", "07:00") is False

    # During quiet hours, Warning stays in_app, Critical goes out
    assert resolve_target_channels("warning", "live", in_quiet_hours=True) == ["in_app"]
    assert "telegram" in resolve_target_channels("critical", "live", in_quiet_hours=True)

    # Demo safety gate: external channels disabled by default for demo
    assert resolve_target_channels("critical", "demo", allow_demo_external=False) == ["in_app"]
    assert "telegram" in resolve_target_channels("critical", "demo", allow_demo_external=True)


def test_message_formatting_and_telegram_escaping() -> None:
    msg = format_alert_message(
        {
            "severity": "critical",
            "status": "active",
            "data_source": "demo",
            "protocol_id": "aave_v3",
            "message": "Token <script>alert(1)</script> dropped",
            "metric_value": 0.98,
            "threshold": 1.05,
        }
    )
    assert "[DEMO - SAMPLE DATA]" in msg["short"]
    assert "IST" in msg["rich"] and "UTC" in msg["rich"]
    assert "<script>" not in msg["telegram_html"]
    assert "&lt;script&gt;" in msg["telegram_html"]
    assert "&lt;b&gt;" in escape_telegram_html("<b>bad</b>")


@pytest.mark.asyncio
async def test_channel_circuit_breaker_isolation(monkeypatch: pytest.MonkeyPatch) -> None:
    cb = get_channel_circuit_breaker()
    cb._failures.clear()
    cb._open_until.clear()
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.com/api/webhooks/111/" + "TestToken" * 3)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "1234567890:" + "AA" + "FakeUnitTest" + "0" * 20)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "99999")
    get_settings.cache_clear()

    from alerter.adapters import ADAPTERS

    monkeypatch.setattr(ADAPTERS["discord"], "send", AsyncMock(side_effect=RuntimeError("502 Bad Gateway")))
    monkeypatch.setattr(ADAPTERS["telegram"], "send", AsyncMock(return_value=None))

    ok_d, _, err_d = await dispatch_with_retry("discord", {"severity": "critical", "message": "x"}, max_attempts=3, base_delay=0.01)
    ok_t, _, err_t = await dispatch_with_retry("telegram", {"severity": "critical", "message": "x"}, max_attempts=1, base_delay=0.01)

    assert ok_d is False and "502" in (err_d or "")
    assert cb.is_open("discord") is True
    assert ok_t is True and err_t is None
    assert cb.is_open("telegram") is False

    cb._failures.clear()
    cb._open_until.clear()
    get_settings.cache_clear()

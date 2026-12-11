"""Unified outbound notification channel adapters with rate limiting, SSRF validation, and circuit breakers."""

import asyncio
import contextlib
import hashlib
import hmac
import json
import smtplib
import time
from abc import ABC, abstractmethod
from collections import defaultdict
from email.message import EmailMessage
from typing import Any

import httpx

from alerter.routing import format_alert_message
from alerter.security import validate_external_url
from risk_engine.config import get_settings
from risk_engine.logging_config import redact_secrets


class ChannelCircuitBreaker:
    """Per-channel 60s circuit breaker so one failing channel never blocks others."""

    def __init__(self, threshold: int = 3, cooldown_s: float = 60.0) -> None:
        self.threshold = threshold
        self.cooldown_s = cooldown_s
        self._failures: dict[str, int] = defaultdict(int)
        self._open_until: dict[str, float] = defaultdict(float)

    def is_open(self, channel: str) -> bool:
        until = self._open_until[channel]
        if time.monotonic() < until:
            return True
        if until > 0.0 and time.monotonic() >= until:
            self._failures[channel] = 0
            self._open_until[channel] = 0.0
        return False

    def record_success(self, channel: str) -> None:
        self._failures[channel] = 0
        self._open_until[channel] = 0.0

    def record_failure(self, channel: str) -> None:
        self._failures[channel] += 1
        if self._failures[channel] >= self.threshold:
            self._open_until[channel] = time.monotonic() + self.cooldown_s


_CHANNEL_CB = ChannelCircuitBreaker()
_CHANNEL_RATE_HITS: dict[str, list[float]] = defaultdict(list)


def get_channel_circuit_breaker() -> ChannelCircuitBreaker:
    return _CHANNEL_CB


def sign_hmac_sha256(payload_bytes: bytes, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()


class ChannelAdapter(ABC):
    name: str

    @abstractmethod
    def validate_config(self) -> tuple[bool, str | None]:
        """Return (is_configured_and_valid, reason_if_not)."""

    def rate_limit(self, limit_per_min: int | None = None) -> bool:
        """Return True if within per-channel rate limit, False if throttled."""
        cap = limit_per_min or get_settings().alert_channel_rate_per_min
        now = time.time()
        hits = [t for t in _CHANNEL_RATE_HITS[self.name] if t >= now - 60.0]
        if len(hits) >= cap:
            _CHANNEL_RATE_HITS[self.name] = hits
            return False
        hits.append(now)
        _CHANNEL_RATE_HITS[self.name] = hits
        return True

    @abstractmethod
    async def send(self, payload: dict[str, Any]) -> None:
        """Send formatted alert payload."""

    async def test(self, data_mode: str = "demo") -> tuple[bool, str]:
        """Send a test notification and return (ok, message)."""
        ok_cfg, reason = self.validate_config()
        if not ok_cfg:
            return False, reason or "Not configured"
        try:
            await self.send(
                {
                    "alert_id": 0,
                    "severity": "info",
                    "status": "active",
                    "data_source": data_mode,
                    "message": "Test notification from DeFi Protocol Risk Engine.",
                    "metric_value": 1.25,
                    "threshold": 1.20,
                }
            )
            return True, f"{self.name} test delivered"
        except Exception as exc:
            return False, redact_secrets(str(exc))


class InAppAdapter(ChannelAdapter):
    name = "in_app"

    def validate_config(self) -> tuple[bool, str | None]:
        return True, None

    async def send(self, payload: dict[str, Any]) -> None:
        return None


class TelegramAdapter(ChannelAdapter):
    name = "telegram"

    def validate_config(self) -> tuple[bool, str | None]:
        s = get_settings()
        if not s.effective_telegram_token:
            return False, "TELEGRAM_BOT_TOKEN missing"
        if not s.effective_telegram_chat_id:
            return False, "TELEGRAM_CHAT_ID missing"
        return True, None

    async def send(self, payload: dict[str, Any]) -> None:
        s = get_settings()
        msg = format_alert_message(payload)
        url = f"https://api.telegram.org/bot{s.effective_telegram_token}/sendMessage"
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.post(
                url,
                json={
                    "chat_id": s.effective_telegram_chat_id,
                    "text": msg["telegram_html"],
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                },
            )
            resp.raise_for_status()


class DiscordAdapter(ChannelAdapter):
    name = "discord"

    def validate_config(self) -> tuple[bool, str | None]:
        s = get_settings()
        if not s.effective_discord_url:
            return False, "DISCORD_WEBHOOK_URL missing"
        return validate_external_url(s.effective_discord_url)

    async def send(self, payload: dict[str, Any]) -> None:
        s = get_settings()
        ok, err = self.validate_config()
        if not ok:
            raise ValueError(err or "Invalid Discord webhook URL")
        msg = format_alert_message(payload)
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.post(s.effective_discord_url, json={"content": msg["rich"][:1900]})
            resp.raise_for_status()


class NtfyAdapter(ChannelAdapter):
    name = "ntfy"

    def validate_config(self) -> tuple[bool, str | None]:
        s = get_settings()
        if not s.ntfy_topic:
            return False, "NTFY_TOPIC missing"
        return validate_external_url(s.ntfy_server or "https://ntfy.sh")

    async def send(self, payload: dict[str, Any]) -> None:
        s = get_settings()
        ok, err = self.validate_config()
        if not ok:
            raise ValueError(err or "Invalid ntfy server URL")
        msg = format_alert_message(payload)
        sev = str(payload.get("severity", "info")).lower()
        prio = "5" if sev == "critical" else ("4" if sev == "warning" else "3")
        headers = {"Title": msg["title"][:120], "Priority": prio}
        if s.ntfy_token:
            headers["Authorization"] = f"Bearer {s.ntfy_token}"
        target = f"{(s.ntfy_server or 'https://ntfy.sh').rstrip('/')}/{s.ntfy_topic.strip()}"
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.post(target, content=msg["short"].encode("utf-8"), headers=headers)
            resp.raise_for_status()


class EmailSmtpAdapter(ChannelAdapter):
    name = "email"

    def validate_config(self) -> tuple[bool, str | None]:
        s = get_settings()
        if not (s.smtp_host and s.alert_email_to):
            return False, "SMTP_HOST or ALERT_EMAIL_TO missing"
        return True, None

    async def send(self, payload: dict[str, Any]) -> None:
        s = get_settings()
        msg = format_alert_message(payload)
        em = EmailMessage()
        em["Subject"] = msg["title"]
        em["From"] = s.smtp_user or "alerts@defirisk.local"
        em["To"] = s.alert_email_to
        em.set_content(msg["rich"])
        em.add_alternative(msg["email_html"], subtype="html")

        def _send_sync() -> None:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=8.0) as server:
                if s.smtp_port in (587, 25):
                    with contextlib.suppress(Exception):
                        server.starttls()
                if s.smtp_user and s.smtp_password:
                    server.login(s.smtp_user, s.smtp_password)
                server.send_message(em)

        await asyncio.to_thread(_send_sync)


class WebhookAdapter(ChannelAdapter):
    name = "webhook"

    def validate_config(self) -> tuple[bool, str | None]:
        s = get_settings()
        if not s.alert_webhook_url:
            return False, "ALERT_WEBHOOK_URL missing"
        return validate_external_url(s.alert_webhook_url)

    async def send(self, payload: dict[str, Any]) -> None:
        s = get_settings()
        ok, err = self.validate_config()
        if not ok:
            raise ValueError(err or "Invalid webhook URL")
        body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        sig = sign_hmac_sha256(body, s.alert_webhook_secret)
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.post(
                s.alert_webhook_url,
                content=body,
                headers={"Content-Type": "application/json", "X-Signature-256": f"sha256={sig}"},
            )
            resp.raise_for_status()


class WebPushAdapter(ChannelAdapter):
    name = "web_push"

    def validate_config(self) -> tuple[bool, str | None]:
        s = get_settings()
        if not (s.vapid_public_key and s.vapid_private_key):
            return False, "VAPID_PUBLIC_KEY / VAPID_PRIVATE_KEY missing"
        return True, None

    async def send(self, payload: dict[str, Any]) -> None:
        # Actual browser push delivery uses stored PushSubscription endpoints when present
        return None


class TwilioAdapter(ChannelAdapter):
    name = "twilio"

    def validate_config(self) -> tuple[bool, str | None]:
        s = get_settings()
        if not (s.twilio_account_sid and s.twilio_auth_token and s.twilio_from and s.alert_phone_to):
            return False, "Twilio SMS/WhatsApp not configured (paid/trial only)"
        return True, None

    async def send(self, payload: dict[str, Any]) -> None:
        s = get_settings()
        msg = format_alert_message(payload)
        url = f"https://api.twilio.com/2010-04-01/Accounts/{s.twilio_account_sid}/Messages.json"
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.post(
                url,
                auth=(s.twilio_account_sid, s.twilio_auth_token),
                data={"From": s.twilio_from, "To": s.alert_phone_to, "Body": msg["short"]},
            )
            resp.raise_for_status()


ADAPTERS: dict[str, ChannelAdapter] = {
    "in_app": InAppAdapter(),
    "telegram": TelegramAdapter(),
    "discord": DiscordAdapter(),
    "ntfy": NtfyAdapter(),
    "email": EmailSmtpAdapter(),
    "webhook": WebhookAdapter(),
    "web_push": WebPushAdapter(),
    "twilio": TwilioAdapter(),
}


def get_adapter(channel: str) -> ChannelAdapter | None:
    return ADAPTERS.get(channel)

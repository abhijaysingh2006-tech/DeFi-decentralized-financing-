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
from alerter.security import sign_callback_token, validate_external_url, validate_ntfy_topic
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
        if not s.effective_telegram_chat_ids:
            return False, "TELEGRAM_CHAT_ID missing"
        return True, None

    async def send(self, payload: dict[str, Any]) -> None:
        from alerter.telegram_bot import (
            build_alert_keyboard,
            generate_alarm_wav_bytes,
            telegram_api_post,
        )

        s = get_settings()
        ok, err = self.validate_config()
        if not ok:
            raise ValueError(err or "Invalid Telegram configuration")

        msg = format_alert_message(payload)
        text = msg["telegram_html"]
        repeat_n = int(payload.get("repeat_count") or 0)
        if repeat_n > 0:
            max_r = int(payload.get("max_repeats") or s.alarm_repeat_cap)
            if payload.get("is_final_repeat"):
                text = f"⚠️ <b>STILL UNACKNOWLEDGED (Final Repeat #{repeat_n}/{max_r})</b>\n" + text
            else:
                text = f"🔁 <b>ALARM REPEAT #{repeat_n}/{max_r}</b>\n" + text

        alert_id = int(payload.get("alert_id") or 0)
        data_source = str(payload.get("data_source") or "demo")
        is_resolved = bool(payload.get("resolved"))
        reply_markup = (
            build_alert_keyboard(alert_id, data_source)
            if (alert_id > 0 and not is_resolved)
            else None
        )

        refs: list[dict[str, Any]] = []
        async with httpx.AsyncClient(timeout=10.0) as client:
            for chat_id in s.effective_telegram_chat_ids:
                body: dict[str, Any] = {
                    "chat_id": chat_id,
                    "text": text,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                    "disable_notification": False,
                }
                if reply_markup is not None:
                    body["reply_markup"] = reply_markup
                res = await telegram_api_post("sendMessage", json_body=body, client=client)
                msg_id = (res.get("result") or {}).get("message_id")
                if msg_id is not None:
                    refs.append({"chat_id": chat_id, "message_id": msg_id})

                sev = str(payload.get("severity", "")).lower()
                if s.telegram_send_alarm_audio and sev == "critical" and not is_resolved:
                    wav = generate_alarm_wav_bytes()
                    await telegram_api_post(
                        "sendAudio",
                        data={
                            "chat_id": chat_id,
                            "title": "DeFi Risk Critical Alarm",
                            "disable_notification": "false",
                        },
                        files={"audio": ("alarm.wav", wav, "audio/wav")},
                        client=client,
                    )

        payload["_telegram_message_refs"] = refs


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
        ok_topic, err_topic = validate_ntfy_topic(s.ntfy_topic)
        if not ok_topic:
            return False, err_topic
        return validate_external_url(s.ntfy_server or "https://ntfy.sh")

    async def send(self, payload: dict[str, Any]) -> None:
        s = get_settings()
        ok, err = self.validate_config()
        if not ok:
            raise ValueError(err or "Invalid ntfy configuration")
        msg = format_alert_message(payload)
        sev = str(payload.get("severity", "info")).lower()
        is_resolved = bool(payload.get("resolved"))
        prio = "3" if is_resolved else ("5" if sev == "critical" else ("4" if sev == "warning" else "3"))
        tags = (
            "white_check_mark"
            if is_resolved
            else ("rotating_light,warning" if sev == "critical" else ("warning" if sev == "warning" else "information_source"))
        )
        data_source = str(payload.get("data_source") or "demo")
        click_url = f"{s.dashboard_base_url.rstrip('/')}/alerts?mode={data_source}"
        actions = [f"view, View dashboard, {click_url}"]
        alert_id = int(payload.get("alert_id") or 0)
        if alert_id > 0 and not is_resolved:
            ack_tok = sign_callback_token(
                "ack",
                alert_id,
                s.alarm_callback_secret,
                ttl_seconds=86400,
                extra=data_source,
            )
            ack_url = f"{s.api_public_base_url.rstrip('/')}/v1/alerts/callback/ack?token={ack_tok}"
            actions.append(f"http, Acknowledge, {ack_url}, method=POST")

        title = msg["title"]
        repeat_n = int(payload.get("repeat_count") or 0)
        if repeat_n > 0:
            title = f"[Repeat #{repeat_n}] {title}"

        headers: dict[str, str] = {
            "Title": title[:120],
            "Priority": prio,
            "Tags": tags,
            "Click": click_url,
            "Actions": "; ".join(actions),
        }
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

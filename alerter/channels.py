"""Outbound alert channel dispatchers with HMAC signing, retry, and backoff."""

import asyncio
import hashlib
import hmac
import json
from typing import Any

import httpx

from risk_engine.config import get_settings


def sign_hmac_sha256(payload_bytes: bytes, secret: str) -> str:
    """Compute hex HMAC-SHA256 signature for webhook verification."""
    return hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()


async def send_webhook(url: str, payload: dict[str, Any], secret: str) -> None:
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    sig = sign_hmac_sha256(body, secret)
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.post(
            url,
            content=body,
            headers={"Content-Type": "application/json", "X-Signature-256": f"sha256={sig}"},
        )
        resp.raise_for_status()


async def send_discord(webhook_url: str, payload: dict[str, Any]) -> None:
    content = f"**[{payload.get('severity', 'INFO').upper()}]** {payload.get('message', '')}"
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.post(webhook_url, json={"content": content})
        resp.raise_for_status()


async def send_telegram(bot_token: str, chat_id: str, payload: dict[str, Any]) -> None:
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    text = f"[{payload.get('severity', 'INFO').upper()}] {payload.get('message', '')}"
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.post(url, json={"chat_id": chat_id, "text": text})
        resp.raise_for_status()


async def send_pagerduty(routing_key: str, payload: dict[str, Any]) -> None:
    pd_payload = {
        "routing_key": routing_key,
        "event_action": "resolve" if payload.get("status") == "resolved" else "trigger",
        "dedup_key": payload.get("dedup_key", "defi-risk"),
        "payload": {
            "summary": payload.get("message", "DeFi Risk Alert"),
            "severity": payload.get("severity", "warning"),
            "source": "defi-protocol-risk-engine",
        },
    }
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.post("https://events.pagerduty.com/v2/enqueue", json=pd_payload)
        resp.raise_for_status()


async def dispatch_with_retry(
    channel: str,
    payload: dict[str, Any],
    max_attempts: int = 3,
    base_delay: float = 0.5,
) -> tuple[bool, int, str | None]:
    """Dispatch alert to channel with exponential backoff. Returns (ok, attempts, last_error)."""
    settings = get_settings()
    last_err: str | None = None

    for attempt in range(1, max_attempts + 1):
        try:
            if channel == "in_app":
                return True, attempt, None
            if channel == "webhook":
                if not settings.alert_webhook_url:
                    return True, attempt, None  # no-op if unconfigured
                await send_webhook(settings.alert_webhook_url, payload, settings.alert_webhook_secret)
                return True, attempt, None
            if channel == "discord":
                if not settings.alert_discord_webhook_url:
                    return True, attempt, None
                await send_discord(settings.alert_discord_webhook_url, payload)
                return True, attempt, None
            if channel == "telegram":
                if not (settings.alert_telegram_bot_token and settings.alert_telegram_chat_id):
                    return True, attempt, None
                await send_telegram(settings.alert_telegram_bot_token, settings.alert_telegram_chat_id, payload)
                return True, attempt, None
            if channel == "pagerduty":
                if not settings.alert_pagerduty_routing_key:
                    return True, attempt, None
                await send_pagerduty(settings.alert_pagerduty_routing_key, payload)
                return True, attempt, None
            return False, attempt, f"Unknown channel: {channel}"
        except Exception as exc:
            last_err = str(exc)
            if attempt < max_attempts:
                await asyncio.sleep(base_delay * (2 ** (attempt - 1)))

    return False, max_attempts, last_err

"""Outbound alert channel dispatchers with retry, jitter, circuit breaker, and secret redaction."""

import asyncio
import random
from typing import Any

import httpx

from alerter.adapters import get_adapter, get_channel_circuit_breaker, sign_hmac_sha256
from risk_engine.config import get_settings
from risk_engine.logging_config import redact_secrets

__all__ = ["dispatch_with_retry", "send_discord", "send_pagerduty", "send_telegram", "send_webhook", "sign_hmac_sha256"]


async def send_webhook(url: str, payload: dict[str, Any], secret: str) -> None:
    import json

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
    base_delay: float = 0.4,
) -> tuple[bool, int, str | None]:
    """Dispatch alert to channel with exponential backoff + jitter and per-channel circuit breaker."""
    settings = get_settings()
    cb = get_channel_circuit_breaker()

    if channel == "pagerduty":
        if not settings.alert_pagerduty_routing_key:
            return True, 1, None
        for attempt in range(1, max_attempts + 1):
            try:
                await send_pagerduty(settings.alert_pagerduty_routing_key, payload)
                return True, attempt, None
            except Exception as exc:
                if attempt == max_attempts:
                    return False, attempt, redact_secrets(str(exc))
                await asyncio.sleep(base_delay * (2 ** (attempt - 1)))

    adapter = get_adapter(channel)
    if adapter is None:
        return False, 1, f"Unknown channel: {channel}"

    ok_cfg, _reason = adapter.validate_config()
    if not ok_cfg:
        return True, 1, None  # Unconfigured channels are clean no-ops

    if cb.is_open(channel):
        return False, 0, f"Circuit breaker open for {channel}"

    if not adapter.rate_limit():
        return False, 0, f"Rate limit exceeded for {channel}"

    last_err: str | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            await adapter.send(payload)
            cb.record_success(channel)
            return True, attempt, None
        except Exception as exc:
            last_err = redact_secrets(str(exc))
            cb.record_failure(channel)
            if attempt < max_attempts:
                jitter = random.uniform(0.0, 0.25)
                await asyncio.sleep(base_delay * (2 ** (attempt - 1)) + jitter)

    return False, max_attempts, last_err

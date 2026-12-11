"""Telegram Bot handler for phone-grade DeFi risk alarms.

Supports:
- Inline keyboards: [Acknowledge] [Snooze 15m] [Snooze 1h] [Open dashboard]
  with HMAC-SHA256 signed, expiring, single-use callback tokens.
- Allowlisted commands: /start, /status, /alerts, /ack, /snooze [30m], /mute [1h],
  /unmute, /test, /help. Unauthorized chat IDs are logged and ignored.
- HTTP 429 `retry_after` backoff honoring Telegram rate limits.
- Locally generated PCM WAV alarm clip (stdlib only) when TELEGRAM_SEND_ALARM_AUDIO=true.
- Long-polling (`TELEGRAM_MODE=polling`, default) and webhook dispatch.
"""
from __future__ import annotations

import asyncio
import contextlib
import io
import logging
import math
import re
import struct
import wave
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from alerter.alarm_manager import AlarmManager
from alerter.security import escape_telegram_html, sign_callback_token, verify_callback_token
from risk_engine.config import get_settings
from risk_engine.db import AlertModel, ProtocolMetricModel, get_async_session_factory
from risk_engine.logging_config import redact_secrets

logger = logging.getLogger(__name__)

_TELEGRAM_API_BASE = "https://api.telegram.org"


def generate_alarm_wav_bytes(duration_sec: float = 1.6, sample_rate: int = 16000) -> bytes:
    """Generate a clean dual-tone alternating alarm WAV clip in memory (zero external files)."""
    num_samples = int(duration_sec * sample_rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(num_samples):
            t = i / sample_rate
            # Alternate between 880 Hz and 1320 Hz every 0.2s with smooth envelope
            freq = 880.0 if int(t / 0.2) % 2 == 0 else 1320.0
            env = min(1.0, (i % int(0.2 * sample_rate)) / 200.0)
            sample = int(20000 * env * math.sin(2.0 * math.pi * freq * t))
            frames.extend(struct.pack("<h", max(-32767, min(32767, sample))))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


def is_chat_allowlisted(chat_id: int | str) -> bool:
    """Verify that chat_id is explicitly present in TELEGRAM_CHAT_ID allowlist."""
    allowlist = get_settings().effective_telegram_chat_ids
    if not allowlist:
        return False
    return str(chat_id).strip() in allowlist


def build_alert_keyboard(
    alert_id: int,
    data_source: str,
    dashboard_url: str | None = None,
) -> dict[str, Any]:
    """Build Telegram inline keyboard with signed callback tokens (<= 64 bytes each)."""
    settings = get_settings()
    secret = settings.alarm_callback_secret
    ack_tok = sign_callback_token("ack", alert_id, secret, ttl_seconds=86400, extra=data_source)
    snz15_tok = sign_callback_token("s15", alert_id, secret, ttl_seconds=86400, extra=data_source)
    snz60_tok = sign_callback_token("s60", alert_id, secret, ttl_seconds=86400, extra=data_source)
    url = dashboard_url or f"{settings.dashboard_base_url.rstrip('/')}/alerts?mode={data_source}"
    second_row: list[dict[str, str]] = [
        {"text": "⏰ Snooze 1h", "callback_data": snz60_tok},
    ]
    # Telegram Bot API rejects localhost/127.0.0.1 URLs in inline_keyboard url buttons
    if url.startswith("https://") and "localhost" not in url and "127.0.0.1" not in url:
        second_row.append({"text": "📊 Open dashboard", "url": url})
    return {
        "inline_keyboard": [
            [
                {"text": "✅ Acknowledge", "callback_data": ack_tok},
                {"text": "🔕 Snooze 15m", "callback_data": snz15_tok},
            ],
            second_row,
        ]
    }


async def telegram_api_post(
    method: str,
    *,
    json_body: dict[str, Any] | None = None,
    files: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    client: httpx.AsyncClient | None = None,
    max_retries: int = 2,
) -> dict[str, Any]:
    """Call Telegram Bot API, honoring HTTP 429 retry_after and redacting tokens from errors."""
    settings = get_settings()
    token = settings.effective_telegram_token
    if not token:
        raise ValueError("TELEGRAM_BOT_TOKEN missing")

    url = f"{_TELEGRAM_API_BASE}/bot{token}/{method}"

    async def _do_post(c: httpx.AsyncClient) -> dict[str, Any]:
        for attempt in range(max_retries + 1):
            try:
                if files is not None:
                    resp = await c.post(url, data=data or {}, files=files)
                else:
                    resp = await c.post(url, json=json_body or {})
                if resp.status_code == 429 and attempt < max_retries:
                    retry_after = 2.0
                    try:
                        body = resp.json()
                        retry_after = float(body.get("parameters", {}).get("retry_after", 2.0))
                    except Exception:  # noqa: BLE001
                        pass
                    await asyncio.sleep(min(max(0.5, retry_after), 30.0))
                    continue
                resp.raise_for_status()
                return resp.json()
            except httpx.HTTPStatusError as exc:
                safe_msg = redact_secrets(str(exc))
                raise RuntimeError(f"Telegram {method} HTTP {exc.response.status_code}: {safe_msg}") from None
            except Exception as exc:  # noqa: BLE001
                if attempt >= max_retries:
                    raise RuntimeError(f"Telegram {method} error: {redact_secrets(str(exc))}") from None
                await asyncio.sleep(0.5 * (attempt + 1))
        return {"ok": False}

    if client is not None:
        return await _do_post(client)
    async with httpx.AsyncClient(timeout=10.0) as owned:
        return await _do_post(owned)


def _format_ack_footer(actor: str, action_label: str) -> str:
    now_utc = datetime.now(UTC)
    now_ist = now_utc + timedelta(hours=5, minutes=30)
    return (
        f"\n\n<b>{escape_telegram_html(action_label)}</b> by "
        f"<code>{escape_telegram_html(actor)}</code> at "
        f"{now_ist.strftime('%H:%M IST')} ({now_utc.strftime('%H:%M UTC')})"
    )


def _parse_duration_minutes(arg: str, default_minutes: int) -> int:
    m = re.match(r"^\s*(\d+)\s*([mh]?)\s*$", (arg or "").lower())
    if not m:
        return default_minutes
    val = int(m.group(1))
    unit = m.group(2) or "m"
    return max(1, min(val * 60 if unit == "h" else val, 1440))


async def handle_telegram_update(
    update: dict[str, Any],
    session: AsyncSession,
    alarm_manager: AlarmManager | None = None,
    *,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Process a single Telegram Update (callback_query or command message)."""
    mgr = alarm_manager or AlarmManager()
    settings = get_settings()

    if "callback_query" in update:
        cb = update["callback_query"]
        cb_id = str(cb.get("id", ""))
        msg = cb.get("message") or {}
        chat_id = str((msg.get("chat") or {}).get("id", ""))
        user = cb.get("from") or {}
        actor = str(user.get("username") or user.get("first_name") or f"tg:{user.get('id', 'user')}")

        if not is_chat_allowlisted(chat_id):
            logger.warning("Ignored Telegram callback from non-allowlisted chat_id=%s", chat_id)
            return {"ok": False, "ignored": True, "reason": "unauthorized_chat"}

        ok, parsed = verify_callback_token(str(cb.get("data", "")), settings.alarm_callback_secret)
        if not ok:
            logger.warning("Rejected Telegram callback token: %s", parsed.get("error"))
            if settings.effective_telegram_token and cb_id:
                with contextlib.suppress(Exception):
                    await telegram_api_post(
                        "answerCallbackQuery",
                        json_body={
                            "callback_query_id": cb_id,
                            "text": f"Invalid or expired button ({parsed.get('error')})",
                            "show_alert": True,
                        },
                        client=client,
                    )
            return {"ok": False, "reason": parsed.get("error")}

        action = parsed["action"]
        alert_id = int(parsed["alert_id"])
        data_source = parsed.get("extra") or None

        if action == "ack":
            alarm = await mgr.acknowledge_alarm(session, alert_id, actor=actor, data_source=data_source)
            status_text = "✅ Acknowledged"
        elif action in ("s15", "s60"):
            mins = 15 if action == "s15" else 60
            alarm = await mgr.snooze_alarm(
                session, alert_id, minutes=mins, actor=actor, data_source=data_source
            )
            status_text = f"🔕 Snoozed {mins}m"
        else:
            return {"ok": False, "reason": "unknown_action"}

        if alarm is None:
            return {"ok": False, "reason": "alert_not_found"}

        # Best-effort UI update on the Telegram message
        if settings.effective_telegram_token:
            try:
                if cb_id:
                    await telegram_api_post(
                        "answerCallbackQuery",
                        json_body={"callback_query_id": cb_id, "text": f"{status_text} (#{alert_id})"},
                        client=client,
                    )
                orig_text = str(msg.get("text") or f"Alert #{alert_id}")
                msg_id = msg.get("message_id")
                if msg_id is not None:
                    await telegram_api_post(
                        "editMessageText",
                        json_body={
                            "chat_id": chat_id,
                            "message_id": msg_id,
                            "text": escape_telegram_html(orig_text, max_len=3200)
                            + _format_ack_footer(actor, status_text),
                            "parse_mode": "HTML",
                            "disable_web_page_preview": True,
                        },
                        client=client,
                    )
            except Exception as exc:  # noqa: BLE001
                logger.debug("Telegram message update failed: %s", exc)

        return {"ok": True, "action": action, "alert_id": alert_id, "state": alarm.state}

    message = update.get("message") or {}
    chat_id = str((message.get("chat") or {}).get("id", ""))
    text = str(message.get("text") or "").strip()
    if not chat_id or not text:
        return {"ok": True, "ignored": True}

    if not is_chat_allowlisted(chat_id):
        logger.warning("Ignored Telegram message from non-allowlisted chat_id=%s", chat_id)
        return {"ok": False, "ignored": True, "reason": "unauthorized_chat"}

    parts = text.split(maxsplit=1)
    cmd = parts[0].split("@")[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""
    user = message.get("from") or {}
    actor = str(user.get("username") or user.get("first_name") or f"tg:{chat_id}")

    reply = ""
    if cmd == "/start":
        reply = (
            "🛡️ <b>DeFi Risk Engine Phone Alarm Linked</b>\n"
            f"Chat ID: <code>{escape_telegram_html(chat_id)}</code> (allowlisted)\n"
            "Use /status, /alerts, /ack, /snooze 30m, /mute 1h, /unmute, /test, or /help."
        )
    elif cmd == "/help":
        reply = (
            "📖 <b>Commands</b>\n"
            "/status — overall risk score &amp; open alerts\n"
            "/alerts — last 5 alerts\n"
            "/ack [id] — acknowledge latest or specific alert (stops repeats)\n"
            "/snooze [30m|1h] — snooze latest alert\n"
            "/mute [1h] — mute all alarms for N minutes\n"
            "/unmute — clear global mute\n"
            "/test — send a test confirmation"
        )
    elif cmd == "/status":
        mode = settings.data_mode
        pr_res = await session.execute(
            select(ProtocolMetricModel).where(ProtocolMetricModel.data_source == mode)
        )
        protocols = list(pr_res.scalars().all())
        max_score = max((p.composite_score for p in protocols), default=0.0)
        al_res = await session.execute(
            select(AlertModel).where(
                AlertModel.data_source == mode,
                AlertModel.status == "active",
            )
        )
        open_count = len(list(al_res.scalars().all()))
        muted = await mgr.is_globally_muted(session, mode)
        reply = (
            f"📊 <b>Status [{escape_telegram_html(mode.upper())}]</b>\n"
            f"Max Protocol Risk Score: <b>{max_score:.1f}/100</b>\n"
            f"Open Alerts: <b>{open_count}</b>\n"
            f"Global Mute: <b>{'ON' if muted else 'OFF'}</b>"
        )
    elif cmd == "/alerts":
        res = await session.execute(
            select(AlertModel).order_by(desc(AlertModel.created_at)).limit(5)
        )
        rows = list(res.scalars().all())
        if not rows:
            reply = "✅ No recent alerts."
        else:
            lines = ["🚨 <b>Last 5 Alerts</b>"]
            for a in rows:
                lines.append(
                    f"#{a.id} [{escape_telegram_html(a.data_source.upper())}] "
                    f"<b>{escape_telegram_html(a.severity.upper())}</b> ({escape_telegram_html(a.status)}) — "
                    f"{escape_telegram_html(a.message, max_len=120)}"
                )
            reply = "\n".join(lines)
    elif cmd == "/ack":
        target_id: int | None = int(arg) if arg.isdigit() else None
        if target_id is None:
            res = await session.execute(
                select(AlertModel)
                .where(AlertModel.status == "active")
                .order_by(desc(AlertModel.created_at))
                .limit(1)
            )
            latest = res.scalars().first()
            target_id = latest.id if latest else None
        if target_id is None:
            reply = "ℹ️ No active alerts to acknowledge."
        else:
            alarm = await mgr.acknowledge_alarm(session, target_id, actor=actor)
            if alarm is None:
                reply = f"❌ Alert #{target_id} not found."
            else:
                reply = f"✅ Alert #{target_id} acknowledged by <code>{escape_telegram_html(actor)}</code>. Repeats stopped."
    elif cmd == "/snooze":
        mins = _parse_duration_minutes(arg, 30)
        res = await session.execute(
            select(AlertModel)
            .where(AlertModel.status == "active")
            .order_by(desc(AlertModel.created_at))
            .limit(1)
        )
        latest = res.scalars().first()
        if latest is None:
            reply = "ℹ️ No active alerts to snooze."
        else:
            await mgr.snooze_alarm(session, latest.id, minutes=mins, actor=actor)
            reply = f"🔕 Alert #{latest.id} snoozed for {mins}m."
    elif cmd == "/mute":
        mins = _parse_duration_minutes(arg, 60)
        until = await mgr.mute_all(session, settings.data_mode, minutes=mins, actor=actor)
        reply = f"🔇 All {settings.data_mode.upper()} alarms muted for {mins}m (until {until.strftime('%H:%M UTC')})."
    elif cmd == "/unmute":
        await mgr.unmute_all(session, settings.data_mode)
        reply = f"🔊 Global mute cleared for {settings.data_mode.upper()}."
    elif cmd == "/test":
        reply = (
            "🔔 <b>[TEST] Phone Alarm Connection Verified</b>\n"
            f"Allowlisted chat <code>{escape_telegram_html(chat_id)}</code> is active."
        )
    else:
        reply = "❓ Unknown command. Send /help for available commands."

    if settings.effective_telegram_token and reply:
        try:
            await telegram_api_post(
                "sendMessage",
                json_body={
                    "chat_id": chat_id,
                    "text": reply,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                },
                client=client,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed sending Telegram command reply: %s", redact_secrets(str(exc)))

    return {"ok": True, "command": cmd, "reply": reply}


async def poll_telegram_updates(stop_event: asyncio.Event | None = None) -> None:
    """Long-poll Telegram getUpdates when TELEGRAM_MODE=polling."""
    settings = get_settings()
    if settings.telegram_mode.lower() != "polling" or not settings.effective_telegram_token:
        return

    offset = 0
    factory = get_async_session_factory()
    mgr = AlarmManager()
    async with httpx.AsyncClient(timeout=35.0) as client:
        while not (stop_event and stop_event.is_set()):
            try:
                data = await telegram_api_post(
                    "getUpdates",
                    json_body={"offset": offset, "timeout": 25},
                    client=client,
                    max_retries=1,
                )
                for upd in data.get("result", []):
                    offset = max(offset, int(upd.get("update_id", 0)) + 1)
                    async with factory() as session:
                        await handle_telegram_update(upd, session, mgr, client=client)
            except asyncio.CancelledError:
                break
            except Exception as exc:  # noqa: BLE001
                logger.warning("Telegram polling error: %s", redact_secrets(str(exc)))
                await asyncio.sleep(5.0)

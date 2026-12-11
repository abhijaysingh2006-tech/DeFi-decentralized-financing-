"""Alert message formatting (IST + UTC, mode tags), severity routing, quiet hours, and digest batching."""

from datetime import UTC, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from alerter.security import escape_telegram_html, sanitize_alert_text

SEVERITY_META: dict[str, tuple[str, str]] = {
    "info": ("ℹ️", "INFO"),
    "warning": ("⚠️", "WARNING"),
    "critical": ("🚨", "CRITICAL"),
}

DEFAULT_ROUTING: dict[str, list[str]] = {
    "info": ["in_app"],
    "warning": ["in_app", "telegram", "ntfy"],
    "critical": ["in_app", "telegram", "discord", "ntfy", "email", "web_push", "webhook"],
}


def format_timestamps(now: datetime | None = None, tz_name: str = "Asia/Kolkata") -> tuple[str, str]:
    """Return (IST_str, UTC_str) formatted cleanly."""
    dt = now or datetime.now(UTC)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    utc_str = dt.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")
    ist_str = dt.astimezone(tz).strftime("%Y-%m-%d %H:%M:%S %Z")
    return ist_str, utc_str


def is_in_quiet_hours(
    now: datetime | None = None,
    tz_name: str = "Asia/Kolkata",
    start_hhmm: str = "23:00",
    end_hhmm: str = "07:00",
) -> bool:
    """Return True if current local time in `tz_name` falls inside [start_hhmm, end_hhmm)."""
    if not start_hhmm or not end_hhmm or start_hhmm == end_hhmm:
        return False
    dt = now or datetime.now(UTC)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")
    local_t = dt.astimezone(tz).time()

    sh, sm = (int(x) for x in start_hhmm.split(":")[:2])
    eh, em = (int(x) for x in end_hhmm.split(":")[:2])
    start_t = time(sh, sm)
    end_t = time(eh, em)

    if start_t < end_t:
        return start_t <= local_t < end_t
    # Overnight window (e.g. 23:00 -> 07:00)
    return local_t >= start_t or local_t < end_t


def resolve_target_channels(
    severity: str,
    data_source: str,
    rule_channels: list[str] | None = None,
    routing_config: dict[str, list[str]] | None = None,
    allow_demo_external: bool = False,
    in_quiet_hours: bool = False,
) -> list[str]:
    """Compute target channels respecting severity routing, Demo safety gate, and quiet hours."""
    if rule_channels and len(rule_channels) > 0:
        channels = list(dict.fromkeys(rule_channels))
    else:
        table = routing_config or DEFAULT_ROUTING
        channels = list(dict.fromkeys(table.get(severity.lower(), ["in_app"])))

    if "in_app" not in channels:
        channels.insert(0, "in_app")

    # Demo safety: external channels ONLY when explicit demo-external toggle is enabled
    if data_source == "demo" and not allow_demo_external:
        return ["in_app"]

    # Quiet hours: only Critical goes out externally
    if in_quiet_hours and severity.lower() != "critical":
        return ["in_app"]

    return channels


def format_alert_message(payload: dict[str, Any], fmt: str = "rich") -> dict[str, str]:
    """Format concise human notification for short (SMS/ntfy), rich (Telegram/Discord), and email (plain + HTML)."""
    sev = str(payload.get("severity", "info")).lower()
    emoji, label = SEVERITY_META.get(sev, ("ℹ️", "INFO"))
    status = str(payload.get("status", "active")).lower()
    data_source = str(payload.get("data_source", "demo")).lower()
    mode_tag = "[DEMO - SAMPLE DATA]" if data_source == "demo" else "[LIVE]"
    resolved_tag = "[RESOLVED] " if status == "resolved" else ""

    raw_msg = sanitize_alert_text(str(payload.get("message", "Risk condition triggered.")), max_len=360)
    protocol = sanitize_alert_text(str(payload.get("protocol_id", "")), max_len=40)
    metric_val = payload.get("metric_value")
    threshold = payload.get("threshold")
    deep_link = str(payload.get("deep_link", f"http://localhost:5173/alerts?mode={data_source}"))
    ist_str, utc_str = format_timestamps(tz_name=str(payload.get("timezone", "Asia/Kolkata")))

    stats = []
    if protocol:
        stats.append(f"Protocol: {protocol}")
    if metric_val is not None:
        stats.append(f"Value: {metric_val}")
    if threshold is not None:
        stats.append(f"Threshold: {threshold}")
    stats_line = " | ".join(stats)

    short_text = f"{emoji} {mode_tag} {resolved_tag}{label}: {raw_msg}"
    if stats_line:
        short_text += f" ({stats_line})"
    short_text = short_text[:300]

    rich_plain = (
        f"{emoji} {mode_tag} {resolved_tag}{label}\n"
        f"{raw_msg}\n"
        + (f"{stats_line}\n" if stats_line else "")
        + f"Time: {ist_str} / {utc_str}\n"
        + f"Inspect: {deep_link}"
    )

    tg_html = (
        f"{emoji} <b>{escape_telegram_html(mode_tag)} {escape_telegram_html(resolved_tag + label)}</b>\n"
        f"{escape_telegram_html(raw_msg)}\n"
        + (f"<code>{escape_telegram_html(stats_line)}</code>\n" if stats_line else "")
        + f"<i>{escape_telegram_html(ist_str)} ({escape_telegram_html(utc_str)})</i>\n"
        + f'<a href="{escape_telegram_html(deep_link, 300)}">Open Dashboard</a>'
    )

    email_html = (
        f"<div style='font-family:Inter,Arial,sans-serif;padding:16px;border:1px solid #e2e8f0;border-radius:10px;'>"
        f"<h2 style='margin:0 0 8px;'>{emoji} {escape_telegram_html(mode_tag)} {escape_telegram_html(resolved_tag + label)}</h2>"
        f"<p style='font-size:15px;margin:0 0 10px;'>{escape_telegram_html(raw_msg)}</p>"
        + (f"<p style='font-family:monospace;background:#f8fafc;padding:8px;border-radius:6px;'>{escape_telegram_html(stats_line)}</p>" if stats_line else "")
        + f"<p style='font-size:12px;color:#64748b;'>{escape_telegram_html(ist_str)} • {escape_telegram_html(utc_str)}</p>"
        + f"<p><a href='{escape_telegram_html(deep_link, 300)}'>Open DeFi Risk Engine</a></p></div>"
    )

    return {
        "short": short_text,
        "rich": rich_plain,
        "telegram_html": tg_html,
        "email_html": email_html,
        "title": f"{emoji} {mode_tag} {resolved_tag}{label}",
    }

"""Security helpers for outbound alert channels: SSRF protection, text escaping, and length capping."""

import hashlib
import hmac
import html
import ipaddress
import re
import secrets
import socket
import time
from urllib.parse import urlparse

_BLOCKED_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "metadata.google.internal"}
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_GUESSABLE_TOPICS = {"test", "alerts", "alert", "defi", "risk", "admin", "notification", "notifications"}
_USED_CALLBACK_NONCES: dict[str, float] = {}


def validate_ntfy_topic(topic: str) -> tuple[bool, str | None]:
    """Enforce that ntfy topic is non-guessable and >= 12 chars."""
    t = (topic or "").strip()
    if not t:
        return False, "NTFY_TOPIC missing"
    if len(t) < 12:
        return False, "NTFY_TOPIC must be at least 12 characters (use generator in Settings)"
    if t.lower() in _GUESSABLE_TOPICS:
        return False, f"NTFY_TOPIC '{t}' is too guessable; generate a random topic"
    return True, None


def sign_callback_token(
    action: str,
    alert_id: int,
    secret: str,
    ttl_seconds: int = 3600,
    extra: str = "",
) -> str:
    """Create a compact signed, expiring callback token with a unique nonce."""
    exp = int(time.time()) + ttl_seconds
    nonce = secrets.token_hex(4)
    body = f"{action}:{alert_id}:{extra}:{exp}:{nonce}"
    sig = hmac.new(secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()[:16]
    return f"{body}:{sig}"


def verify_callback_token(
    token: str,
    secret: str,
    *,
    consume_nonce: bool = True,
) -> tuple[bool, dict[str, str]]:
    """Verify HMAC signature, expiration, and single-use nonce (rejects replays)."""
    parts = (token or "").split(":")
    if len(parts) != 6:
        return False, {"error": "Malformed callback token"}
    action, alert_id_s, extra, exp_s, nonce, sig = parts
    body = f"{action}:{alert_id_s}:{extra}:{exp_s}:{nonce}"
    expected = hmac.new(secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()[:16]
    if not hmac.compare_digest(sig, expected):
        return False, {"error": "Invalid callback signature"}
    try:
        exp = int(exp_s)
    except ValueError:
        return False, {"error": "Invalid expiration"}
    now = time.time()
    if now > exp:
        return False, {"error": "Callback token expired"}
    if consume_nonce:
        # Prune expired nonces and reject replays
        for k in [k for k, v in _USED_CALLBACK_NONCES.items() if v < now]:
            del _USED_CALLBACK_NONCES[k]
        if nonce in _USED_CALLBACK_NONCES:
            return False, {"error": "Callback token replay rejected"}
        _USED_CALLBACK_NONCES[nonce] = float(exp)
    return True, {"action": action, "alert_id": alert_id_s, "extra": extra}


def sanitize_alert_text(text: str, max_len: int = 500) -> str:
    """Strip control characters and cap length for untrusted on-chain/user labels."""
    cleaned = _CTRL_RE.sub("", str(text)).strip()
    return cleaned[:max_len]


def escape_telegram_html(text: str, max_len: int = 1000) -> str:
    """Safely escape untrusted text for Telegram HTML parse_mode."""
    return html.escape(sanitize_alert_text(text, max_len=max_len), quote=False)


def _is_forbidden_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_external_url(url: str, *, resolve_dns: bool = False) -> tuple[bool, str | None]:
    """Validate that an outbound webhook/push URL is HTTPS and does not target internal/private IPs (SSRF guard)."""
    raw = (url or "").strip()
    if not raw:
        return False, "URL is empty"
    parsed = urlparse(raw)
    if parsed.scheme.lower() != "https":
        return False, "Only https:// URLs are permitted for external webhooks"
    host = (parsed.hostname or "").strip().lower()
    if not host or host in _BLOCKED_HOSTS or host.endswith(".local") or host.endswith(".internal"):
        return False, f"Blocked internal host: {host}"

    # Direct IP literal check
    try:
        ipaddress.ip_address(host)
        if _is_forbidden_ip(host):
            return False, f"Blocked private/internal IP: {host}"
    except ValueError:
        pass

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
            for info in infos:
                addr = str(info[4][0])
                if _is_forbidden_ip(addr):
                    return False, f"Hostname resolves to blocked IP: {addr}"
        except OSError:
            pass

    return True, None

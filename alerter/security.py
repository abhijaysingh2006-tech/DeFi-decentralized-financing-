"""Security helpers for outbound alert channels: SSRF protection, text escaping, and length capping."""

import html
import ipaddress
import re
import socket
from urllib.parse import urlparse

_BLOCKED_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "metadata.google.internal"}
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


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

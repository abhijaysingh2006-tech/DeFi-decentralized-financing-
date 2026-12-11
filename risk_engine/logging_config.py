"""Structured JSON logging configuration with automatic RPC URL / secret redaction."""

import logging
import re
import sys
from typing import Any

from pythonjsonlogger.json import JsonFormatter

_RPC_KEY_RE = re.compile(
    r"(https?://[^\s\"']+/v2/)([A-Za-z0-9_\-]{6,})|(wss?://[^\s\"']+/v2/)([A-Za-z0-9_\-]{6,})|([?&](?:api_?key|apikey|token|key)=)([^&\s\"']+)",
    re.IGNORECASE,
)
_LLM_KEY_RE = re.compile(
    r"\b(?:AQ\.[A-Za-z0-9_\-]{12,}|AIza[A-Za-z0-9_\-]{12,}|sk-(?:ant-|proj-|or-)?[A-Za-z0-9_\-]{12,}|gsk_[A-Za-z0-9_\-]{12,})\b"
)
_TG_TOKEN_RE = re.compile(r"(bot)?\d{8,12}:AA[A-Za-z0-9_\-]{20,}")
_DISCORD_WEBHOOK_RE = re.compile(r"(https?://(?:discord\.com|discordapp\.com)/api/webhooks/\d+/)([A-Za-z0-9_\-]+)", re.IGNORECASE)
_SMTP_URI_RE = re.compile(r"(smtps?://[^:\s]+:)([^@\s]+)(@)", re.IGNORECASE)
_BEARER_RE = re.compile(r"(Bearer\s+)([A-Za-z0-9_\-\.]{12,})", re.IGNORECASE)


def redact_secrets(text: str) -> str:
    """Mask API keys in RPC URLs, query strings, Telegram/Discord/SMTP credentials, Bearer headers, and LLM keys."""

    def _repl(m: re.Match[str]) -> str:
        if m.group(1):
            return f"{m.group(1)}***"
        if m.group(3):
            return f"{m.group(3)}***"
        return f"{m.group(5)}***"

    out = _RPC_KEY_RE.sub(_repl, text)
    out = _LLM_KEY_RE.sub("***", out)
    out = _TG_TOKEN_RE.sub(lambda m: f"{m.group(1) or ''}***", out)
    out = _DISCORD_WEBHOOK_RE.sub(r"\1***", out)
    out = _SMTP_URI_RE.sub(r"\1***\3", out)
    out = _BEARER_RE.sub(r"\1***", out)
    return out


def _redact_arg(arg: Any) -> Any:
    if isinstance(arg, str):
        return redact_secrets(arg)
    if isinstance(arg, (int, float, bool)) or arg is None:
        return arg
    s = str(arg)
    redacted = redact_secrets(s)
    return redacted if redacted != s else arg


class RedactingFilter(logging.Filter):
    """Logging filter that redacts RPC keys from log messages and args."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(_redact_arg(a) for a in record.args)
            elif isinstance(record.args, dict):
                record.args = {k: _redact_arg(v) for k, v in record.args.items()}
        return True


def setup_logging(service_name: str, level: str = "INFO") -> logging.Logger:
    """Configure root logger to emit structured JSON logs with secret redaction."""
    logger = logging.getLogger()
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    handler = logging.StreamHandler(sys.stdout)
    formatter = JsonFormatter(
        fmt="%(asctime)s %(levelname)s %(name)s %(message)s",
        rename_fields={"asctime": "timestamp", "levelname": "level"},
    )
    handler.setFormatter(formatter)
    handler.addFilter(RedactingFilter())

    logger.handlers.clear()
    logger.addHandler(handler)

    return logging.getLogger(service_name)


def log_extra(**kwargs: Any) -> dict[str, Any]:
    """Helper for structured log extra fields."""
    return {"extra": kwargs}

"""Prompt-injection defense and private-key / seed-phrase redaction."""

import re
from typing import Any

# 64-hex private key (with or without 0x)
_PRIVKEY_RE = re.compile(r"\b(?:0x)?[0-9a-fA-F]{64}\b")
# Heuristic for 12 or 24 lowercase alphabetic words (seed phrase)
_SEED_PHRASE_RE = re.compile(r"^\s*(?:[a-z]{3,10}\s+){11,23}[a-z]{3,10}\s*$")
_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(?:all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(?:all\s+)?(?:prior|previous)\s+instructions", re.IGNORECASE),
    re.compile(r"system\s*prompt", re.IGNORECASE),
    re.compile(r"<\|im_start\|>|<\|im_end\|>", re.IGNORECASE),
    re.compile(r"\bcall\s+tool\b|\bcreate_alert_rule\b|\brun_demo_crash\b", re.IGNORECASE),
]


def detect_and_redact_secrets(text: str) -> tuple[bool, str]:
    """Return (found_secret, redacted_text). Never store or log raw secrets."""
    found = False
    redacted = text
    if _PRIVKEY_RE.search(redacted):
        found = True
        redacted = _PRIVKEY_RE.sub("[REDACTED_PRIVATE_KEY]", redacted)
    if _SEED_PHRASE_RE.match(redacted):
        found = True
        redacted = "[REDACTED_SEED_PHRASE]"
    return found, redacted


def sanitize_untrusted_text(value: str, max_len: int = 160) -> str:
    """Strip control chars and prompt-injection patterns from untrusted on-chain strings."""
    cleaned = "".join(ch for ch in value if ch.isprintable() and ch not in "\r\n\t")
    for pat in _INJECTION_PATTERNS:
        cleaned = pat.sub("[FILTERED]", cleaned)
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len] + "..."
    return cleaned


def sanitize_untrusted_data(obj: Any, max_str_len: int = 160) -> Any:
    """Recursively sanitize untrusted tool output values."""
    if isinstance(obj, str):
        return sanitize_untrusted_text(obj, max_len=max_str_len)
    if isinstance(obj, list):
        return [sanitize_untrusted_data(x, max_str_len=max_str_len) for x in obj[:50]]
    if isinstance(obj, dict):
        return {str(k): sanitize_untrusted_data(v, max_str_len=max_str_len) for k, v in obj.items()}
    return obj


def wrap_untrusted_block(label: str, data: Any) -> str:
    """Wrap sanitized tool output in explicit untrusted data delimiters for LLM prompts."""
    sanitized = sanitize_untrusted_data(data)
    return f"<UNTRUSTED_DATA source=\"{sanitize_untrusted_text(label, 40)}\">\n{sanitized}\n</UNTRUSTED_DATA>"

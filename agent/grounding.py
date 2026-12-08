"""Grounding rules: numeric verification, selective redaction, financial advice guard, Based-on footer."""

import logging
import re
from typing import Any

from risk_engine.config import get_settings

logger = logging.getLogger("agent.grounding")

_NUMBER_RE = re.compile(r"(?<![a-zA-Z0-9_])([-+]?\d+(?:,\d{3})*(?:\.\d+)?)([KMBkmb])?(%?)")
_ADVICE_RE = re.compile(
    r"\bshould\s+i\s+(?:buy|sell|borrow|repay|deposit|withdraw|short|long|ape|invest)\b",
    re.IGNORECASE,
)
_DEFI_KEYWORDS = {
    "aave", "compound", "maker", "sky", "morpho", "defi", "risk", "health", "hf",
    "liquidat", "oracle", "alert", "protocol", "wallet", "0x", "eth", "wbtc", "crv",
    "usdc", "dai", "ltv", "utilization", "slippage", "twap", "whale", "bad debt",
    "cascade", "crash", "market", "safe", "score", "changed", "24h", "glossary",
    "collateral", "debt", "borrow", "snooze", "rule", "simulate", "drop", "price",
}
_OUT_OF_SCOPE_RE = re.compile(
    r"\b(weather|recipe|cook|movie|football|soccer|homework|poem|joke|stock\s+market)\b",
    re.IGNORECASE,
)

_UNIT_MULT = {"k": 1e3, "m": 1e6, "b": 1e9}


def _parse_numeric_candidates(raw_num: str, suffix: str) -> list[float]:
    base = abs(float(raw_num.replace(",", "")))
    candidates = [base]
    if suffix:
        candidates.append(base * _UNIT_MULT.get(suffix.lower(), 1.0))
    return candidates


def _extract_floats(obj: Any, out: set[float]) -> None:
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        val = abs(float(obj))
        out.add(val)
        out.add(val * 100.0)
        out.add(val / 1e3)
        out.add(val / 1e6)
        out.add(val / 1e9)
    elif isinstance(obj, str):
        for num_str, suffix, _pct in _NUMBER_RE.findall(obj):
            try:
                for c in _parse_numeric_candidates(num_str, suffix):
                    out.add(c)
            except ValueError:
                pass
    elif isinstance(obj, list):
        for item in obj:
            _extract_floats(item, out)
    elif isinstance(obj, dict):
        for v in obj.values():
            _extract_floats(v, out)


def verify_numbers_grounded(
    answer_text: str,
    tool_outputs: list[Any],
    rel_tolerance: float = 0.05,
    abs_tolerance: float = 0.5,
) -> tuple[bool, list[str]]:
    """Verify every numeric claim in `answer_text` traces to `tool_outputs`."""
    allowed: set[float] = {0.0, 1.0, 100.0, 24.0, 15.0, 60.0}
    for out in tool_outputs:
        _extract_floats(out, allowed)

    ungrounded: list[str] = []
    for match in _NUMBER_RE.finditer(answer_text):
        num_str, suffix, _pct = match.groups()
        try:
            candidates = _parse_numeric_candidates(num_str, suffix)
        except ValueError:
            continue
        matched = any(
            abs(c - a) <= max(abs_tolerance, abs(a) * rel_tolerance)
            for c in candidates
            for a in allowed
        )
        if not matched:
            ungrounded.append(match.group(0))

    return len(ungrounded) == 0, ungrounded


def redact_ungrounded_numbers(
    answer_text: str,
    tool_outputs: list[Any],
    rel_tolerance: float = 0.05,
    abs_tolerance: float = 0.5,
) -> tuple[str, list[str]]:
    """Replace only unverified numbers with `[unverified]`, preserving the rest of the answer."""
    allowed: set[float] = {0.0, 1.0, 100.0, 24.0, 15.0, 60.0}
    for out in tool_outputs:
        _extract_floats(out, allowed)

    ungrounded: list[str] = []

    def _repl(match: re.Match[str]) -> str:
        num_str, suffix, _pct = match.groups()
        try:
            candidates = _parse_numeric_candidates(num_str, suffix)
        except ValueError:
            return match.group(0)
        matched = any(
            abs(c - a) <= max(abs_tolerance, abs(a) * rel_tolerance)
            for c in candidates
            for a in allowed
        )
        if matched:
            return match.group(0)
        token = match.group(0)
        ungrounded.append(token)
        logger.warning("Blanked unverified number '%s' not found in tool outputs", token)
        return "[unverified]"

    cleaned = _NUMBER_RE.sub(_repl, answer_text)
    return cleaned, ungrounded


def is_financial_advice_question(message: str) -> bool:
    return bool(_ADVICE_RE.search(message))


def is_out_of_scope(message: str) -> bool:
    low = message.lower()
    if any(kw in low for kw in _DEFI_KEYWORDS):
        return False
    return bool(_OUT_OF_SCOPE_RE.search(low))


def format_based_on(tool_traces: list[dict[str, Any]], data_mode: str = "demo") -> str:
    """Build the mandatory 'Based on' provenance footer."""
    if not tool_traces:
        return f"Based on: local glossary & system state ({data_mode} mode)."
    names = ", ".join(dict.fromkeys(t["tool"] for t in tool_traces))
    as_ofs = [t.get("as_of") for t in tool_traces if t.get("as_of")]
    fresh_vals = [float(t.get("data_freshness_seconds", 0.0)) for t in tool_traces]
    max_fresh = max(fresh_vals) if fresh_vals else 0.0
    as_of_str = str(as_ofs[-1])[:19].replace("T", " ") + " UTC" if as_ofs else "now"
    stale_note = " — STALE DATA (>60s)" if max_fresh > 60 else ""
    mode_note = (
        f"Live mode (active borrowers last {get_settings().bootstrap_lookback_days}d)"
        if data_mode == "live"
        else "Demo mode"
    )
    return f"Based on: {names} (as of {as_of_str}, {max_fresh:.0f}s old, {mode_note}{stale_note})."

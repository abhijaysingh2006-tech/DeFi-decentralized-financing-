"""Alert deduplication, cooldown, escalation bypass, and hysteresis logic."""

from typing import Literal

Severity = Literal["info", "warning", "critical"]
Operator = Literal["lt", "lte", "gt", "gte", "eq"]

SEVERITY_RANK: dict[str, int] = {"info": 1, "warning": 2, "critical": 3}


def compare_metric(value: float, operator: Operator, threshold: float) -> bool:
    if operator == "lt":
        return value < threshold
    if operator == "lte":
        return value <= threshold
    if operator == "gt":
        return value > threshold
    if operator == "gte":
        return value >= threshold
    return abs(value - threshold) < 1e-9


def evaluate_hysteresis(
    value: float,
    operator: Operator,
    trigger_threshold: float,
    clear_threshold: float,
    currently_active: bool,
) -> Literal["trigger", "clear", "noop"]:
    """Evaluate rule with hysteresis to prevent flapping.

    When not active, fires if `compare_metric(value, operator, trigger_threshold)` is True.
    When active, clears only when value crosses `clear_threshold` in the opposite direction.
    """
    if not currently_active:
        return "trigger" if compare_metric(value, operator, trigger_threshold) else "noop"

    # Active: check clear condition (opposite side of clear_threshold)
    if operator in ("lt", "lte"):
        cleared = value >= clear_threshold
    elif operator in ("gt", "gte"):
        cleared = value <= clear_threshold
    else:
        cleared = abs(value - clear_threshold) > 1e-6

    return "clear" if cleared else "noop"


def should_dispatch_alert(
    new_severity: str,
    prev_severity: str | None,
    in_cooldown: bool,
) -> bool:
    """Return True if alert should be dispatched (escalation bypasses cooldown)."""
    new_rank = SEVERITY_RANK.get(new_severity, 1)
    prev_rank = SEVERITY_RANK.get(prev_severity or "", 0)
    if new_rank > prev_rank and prev_rank > 0:
        return True
    return not in_cooldown

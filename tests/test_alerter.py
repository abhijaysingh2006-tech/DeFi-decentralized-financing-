"""Tests for alerter deduplication, cooldown, escalation bypass, hysteresis, and HMAC."""

from alerter.channels import sign_hmac_sha256
from alerter.dedup import evaluate_hysteresis, should_dispatch_alert


def test_hysteresis_prevents_flapping() -> None:
    # Rule: trigger when HF < 1.05, clear when HF >= 1.15
    assert evaluate_hysteresis(1.04, "lt", 1.05, 1.15, currently_active=False) == "trigger"
    # While active, 1.08 is above 1.05 but below clear_threshold 1.15 -> noop (no flap)
    assert evaluate_hysteresis(1.08, "lt", 1.05, 1.15, currently_active=True) == "noop"
    # Only clears at >= 1.15
    assert evaluate_hysteresis(1.16, "lt", 1.05, 1.15, currently_active=True) == "clear"


def test_escalation_bypasses_cooldown() -> None:
    # Same severity in cooldown -> suppressed
    assert not should_dispatch_alert("warning", "warning", in_cooldown=True)
    # Escalation warning -> critical bypasses cooldown
    assert should_dispatch_alert("critical", "warning", in_cooldown=True)
    # Outside cooldown -> allowed
    assert should_dispatch_alert("warning", "warning", in_cooldown=False)


def test_hmac_signature_deterministic() -> None:
    sig1 = sign_hmac_sha256(b'{"alert":1}', "secret")
    sig2 = sign_hmac_sha256(b'{"alert":1}', "secret")
    sig3 = sign_hmac_sha256(b'{"alert":2}', "secret")
    assert sig1 == sig2
    assert sig1 != sig3
    assert len(sig1) == 64

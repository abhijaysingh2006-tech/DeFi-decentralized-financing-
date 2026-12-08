"""Alerter service: consumes stream:alerts, evaluates DB rules, deduplicates, and dispatches."""

import asyncio
import contextlib
import json
from datetime import UTC, datetime
from typing import Any

import redis.asyncio as aioredis
from prometheus_client import start_http_server
from sqlalchemy import select

from alerter.channels import dispatch_with_retry
from alerter.dedup import evaluate_hysteresis, should_dispatch_alert
from risk_engine.config import get_settings
from risk_engine.db import AlertDeliveryModel, AlertModel, AlertRuleModel, get_async_session_factory
from risk_engine.logging_config import setup_logging
from risk_engine.metrics import ALERTS_EMITTED_TOTAL

STREAM_ALERTS = "stream:alerts"
STREAM_UPDATES = "stream:updates"
CONSUMER_GROUP = "alerter-group"
CONSUMER_NAME = "alerter-1"
logger = setup_logging("alerter", get_settings().log_level)


async def process_alert_signal(
    signal: dict[str, Any],
    redis_client: aioredis.Redis,
    session_factory: Any,
) -> None:
    """Match incoming metric signal against enabled alert_rules and dispatch with dedup."""
    settings = get_settings()
    now = datetime.now(UTC)
    metric = str(signal.get("metric", ""))
    scope_key = str(signal.get("scope_key", "*"))
    value = float(signal.get("value", 0.0))
    signal_msg = str(signal.get("message", f"{metric} = {value}"))

    cooldown_map = {
        "info": settings.alert_cooldown_info,
        "warning": settings.alert_cooldown_warning,
        "critical": settings.alert_cooldown_critical,
    }

    async with session_factory() as session:
        rules = (
            await session.execute(
                select(AlertRuleModel).where(AlertRuleModel.enabled.is_(True), AlertRuleModel.metric == metric)
            )
        ).scalars().all()

        for rule in rules:
            if rule.scope_value != "*" and rule.scope_value not in scope_key:
                continue

            dedup_key = f"{rule.id}:{scope_key}"
            existing = (
                await session.execute(
                    select(AlertModel).where(AlertModel.dedup_key == dedup_key, AlertModel.status == "active")
                )
            ).scalars().first()

            action = evaluate_hysteresis(
                value=value,
                operator=rule.operator,  # type: ignore[arg-type]
                trigger_threshold=rule.threshold,
                clear_threshold=rule.clear_threshold,
                currently_active=existing is not None,
            )

            if action == "clear" and existing is not None:
                existing.status = "resolved"
                existing.resolved_at = now
                existing.updated_at = now
                await session.commit()
                ALERTS_EMITTED_TOTAL.labels(severity=rule.severity, status="resolved").inc()
                await redis_client.xadd(
                    STREAM_UPDATES,
                    {"data": json.dumps({"type": "alert_resolved", "alert_id": existing.id, "dedup_key": dedup_key})},
                )
                for ch in (rule.channels or ["in_app"]):
                    await dispatch_with_retry(
                        ch,
                        {
                            "alert_id": existing.id,
                            "dedup_key": dedup_key,
                            "severity": rule.severity,
                            "status": "resolved",
                            "message": f"[RESOLVED] {rule.name}: {metric}={value:.3f}",
                        },
                    )
                continue

            if action != "trigger":
                continue

            cooldown_key = f"alert:cooldown:{dedup_key}"
            prev_sev = await redis_client.get(cooldown_key)
            in_cooldown = prev_sev is not None

            if not should_dispatch_alert(rule.severity, prev_sev, in_cooldown):
                continue

            alert = AlertModel(
                rule_id=rule.id,
                scope_key=scope_key,
                dedup_key=dedup_key,
                severity=rule.severity,
                status="active",
                message=signal_msg,
                metric_value=value,
                threshold=rule.threshold,
                created_at=now,
                updated_at=now,
            )
            session.add(alert)
            await session.flush()

            ttl = cooldown_map.get(rule.severity, 120)
            await redis_client.set(cooldown_key, rule.severity, ex=ttl)
            ALERTS_EMITTED_TOTAL.labels(severity=rule.severity, status="active").inc()

            payload = {
                "alert_id": alert.id,
                "rule_id": rule.id,
                "rule_name": rule.name,
                "dedup_key": dedup_key,
                "severity": rule.severity,
                "status": "active",
                "metric": metric,
                "value": value,
                "threshold": rule.threshold,
                "message": signal_msg,
                "timestamp": now.isoformat(),
            }
            for ch in (rule.channels or ["in_app"]):
                ok, attempts, err = await dispatch_with_retry(ch, payload)
                session.add(
                    AlertDeliveryModel(
                        alert_id=alert.id,
                        channel=ch,
                        status="sent" if ok else "dlq",
                        attempts=attempts,
                        last_error=err,
                        payload=payload,
                    )
                )

            await session.commit()
            await redis_client.xadd(
                STREAM_UPDATES,
                {"data": json.dumps({"type": "alert", "alert": payload})},
            )


async def run_alerter() -> None:
    settings = get_settings()
    start_http_server(9103)
    redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)
    session_factory = get_async_session_factory()

    with contextlib.suppress(Exception):
        await redis_client.xgroup_create(STREAM_ALERTS, CONSUMER_GROUP, id="0", mkstream=True)

    logger.info("alerter service started, listening on %s", STREAM_ALERTS)
    while True:
        try:
            messages = await redis_client.xreadgroup(
                CONSUMER_GROUP, CONSUMER_NAME, {STREAM_ALERTS: ">"}, count=50, block=1000
            )
            if not messages:
                continue
            for _stream, entries in messages:
                for msg_id, fields in entries:
                    try:
                        signal = json.loads(fields.get("data", "{}"))
                        await process_alert_signal(signal, redis_client, session_factory)
                    except Exception as exc:
                        logger.exception("Failed processing alert signal %s: %s", msg_id, exc)
                    finally:
                        await redis_client.xack(STREAM_ALERTS, CONSUMER_GROUP, msg_id)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.exception("Alerter loop error: %s", exc)
            await asyncio.sleep(1.0)


if __name__ == "__main__":
    asyncio.run(run_alerter())

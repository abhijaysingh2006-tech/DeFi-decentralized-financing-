"""Alerter service: consumes stream:alerts, evaluates DB rules, deduplicates, and dispatches."""

import asyncio
import contextlib
import json
import time
from datetime import UTC, datetime
from typing import Any

import redis.asyncio as aioredis
from prometheus_client import start_http_server
from sqlalchemy import select

from alerter.alarm_manager import AlarmManager
from alerter.channels import dispatch_with_retry
from alerter.dedup import evaluate_hysteresis, should_dispatch_alert
from alerter.routing import is_in_quiet_hours, resolve_target_channels
from alerter.telegram_bot import poll_telegram_updates
from risk_engine.config import get_settings
from risk_engine.db import (
    AlertDeliveryModel,
    AlertModel,
    AlertRuleModel,
    NotificationSettingsModel,
    get_async_session_factory,
)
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
    data_source = str(signal.get("data_source", "demo"))
    signal_msg = str(signal.get("message", f"{metric} = {value}"))

    cooldown_map = {
        "info": settings.alert_cooldown_info,
        "warning": settings.alert_cooldown_warning,
        "critical": settings.alert_cooldown_critical,
    }

    async with session_factory() as session:
        notif_cfg = (await session.execute(select(NotificationSettingsModel).where(NotificationSettingsModel.id == 1))).scalars().first()
        quiet_now = bool(
            notif_cfg.quiet_hours_enabled
            and is_in_quiet_hours(now, notif_cfg.timezone, notif_cfg.quiet_hours_start, notif_cfg.quiet_hours_end)
        ) if notif_cfg else is_in_quiet_hours(now, settings.alert_timezone, settings.alert_quiet_hours_start, settings.alert_quiet_hours_end)
        allow_demo_ext = notif_cfg.send_demo_external if notif_cfg else settings.allow_demo_external_alerts
        routing_cfg = notif_cfg.routing if (notif_cfg and notif_cfg.routing) else None

        rules = (
            await session.execute(
                select(AlertRuleModel).where(
                    AlertRuleModel.enabled.is_(True),
                    AlertRuleModel.metric == metric,
                    AlertRuleModel.data_source == data_source,
                )
            )
        ).scalars().all()

        for rule in rules:
            if rule.scope_value != "*" and rule.scope_value not in scope_key:
                continue

            dedup_key = f"{rule.id}:{scope_key}"
            existing = (
                await session.execute(
                    select(AlertModel).where(
                        AlertModel.dedup_key == dedup_key,
                        AlertModel.status == "active",
                        AlertModel.data_source == data_source,
                    )
                )
            ).scalars().first()

            action = evaluate_hysteresis(
                value=value,
                operator=rule.operator,  # type: ignore[arg-type]
                trigger_threshold=rule.threshold,
                clear_threshold=rule.clear_threshold,
                currently_active=existing is not None,
            )

            target_channels = resolve_target_channels(
                severity=rule.severity,
                data_source=data_source,
                rule_channels=rule.channels,
                routing_config=routing_cfg,
                allow_demo_external=allow_demo_ext,
                in_quiet_hours=quiet_now,
            )

            if action == "clear" and existing is not None:
                existing.status = "resolved"
                existing.resolved_at = now
                existing.updated_at = now
                await session.commit()
                await AlarmManager(redis_client).resolve_alarm(
                    session, existing.id, data_source=data_source, now=now
                )
                ALERTS_EMITTED_TOTAL.labels(severity=rule.severity, status="resolved").inc()
                await redis_client.xadd(
                    STREAM_UPDATES,
                    {"data": json.dumps({"type": "alert_resolved", "alert_id": existing.id, "dedup_key": dedup_key, "data_source": data_source})},
                )
                for ch in target_channels:
                    await dispatch_with_retry(
                        ch,
                        {
                            "alert_id": existing.id,
                            "dedup_key": dedup_key,
                            "severity": rule.severity,
                            "status": "resolved",
                            "resolved": True,
                            "data_source": data_source,
                            "message": f"[RESOLVED] {rule.name}: {metric}={value:.3f}",
                        },
                    )
                continue

            if action != "trigger":
                continue

            cooldown_key = f"alert:cooldown:{data_source}:{dedup_key}"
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
                data_source=data_source,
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
                "data_source": data_source,
                "metric": metric,
                "metric_value": value,
                "threshold": rule.threshold,
                "message": signal_msg,
                "timestamp": now.isoformat(),
            }
            telegram_refs: list[dict[str, Any]] = []
            for ch in target_channels:
                t0 = time.perf_counter()
                ok, attempts, err = await dispatch_with_retry(ch, payload)
                lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                if ch == "telegram" and payload.get("_telegram_message_refs"):
                    telegram_refs.extend(payload["_telegram_message_refs"])
                session.add(
                    AlertDeliveryModel(
                        alert_id=alert.id,
                        channel=ch,
                        status="sent" if ok else "dlq",
                        attempts=attempts,
                        latency_ms=lat_ms,
                        last_error=err,
                        payload={k: v for k, v in payload.items() if not k.startswith("_")},
                        data_source=data_source,
                    )
                )

            await session.commit()
            if rule.severity == "critical":
                await AlarmManager(redis_client).register_critical_alarm(
                    session,
                    alert,
                    telegram_message_ids=telegram_refs,
                    now=now,
                )
            await redis_client.xadd(
                STREAM_UPDATES,
                {"data": json.dumps({"type": "alert", "data_source": data_source, "alert": {k: v for k, v in payload.items() if not k.startswith("_")}})},
            )


async def dispatch_alarm_repeat(
    session_factory: Any,
    redis_client: Any,
    alert: AlertModel,
    alarm: Any,
    *,
    is_final_cap_notice: bool = False,
) -> None:
    """Dispatch a repeat-until-ack notification to Telegram and ntfy for a due Critical alarm."""
    now = datetime.now(UTC)
    s = get_settings()
    async with session_factory() as session:
        cfg = (
            await session.execute(
                select(NotificationSettingsModel).where(NotificationSettingsModel.id == 1)
            )
        ).scalars().first()
        allow_demo_ext = cfg.send_demo_external if cfg else s.allow_demo_external_alerts
        channels = resolve_target_channels(
            severity=alert.severity,
            data_source=alert.data_source,
            routing_config=cfg.routing if (cfg and cfg.routing) else None,
            allow_demo_external=allow_demo_ext,
            in_quiet_hours=False,  # Critical repeats bypass quiet hours
        )
        phone_channels = [ch for ch in channels if ch in ("telegram", "ntfy")]
        payload: dict[str, Any] = {
            "alert_id": alert.id,
            "severity": alert.severity,
            "status": alert.status,
            "data_source": alert.data_source,
            "message": alert.message,
            "metric_value": alert.metric_value,
            "threshold": alert.threshold,
            "repeat_count": alarm.repeat_count,
            "max_repeats": alarm.max_repeats,
            "is_final_repeat": is_final_cap_notice,
            "timestamp": now.isoformat(),
        }
        for ch in phone_channels:
            t0 = time.perf_counter()
            ok, attempts, err = await dispatch_with_retry(ch, payload, max_attempts=2)
            lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            session.add(
                AlertDeliveryModel(
                    alert_id=alert.id,
                    channel=ch,
                    status="sent" if ok else "dlq",
                    attempts=attempts,
                    latency_ms=lat_ms,
                    last_error=err,
                    payload={k: v for k, v in payload.items() if not k.startswith("_")},
                    data_source=alert.data_source,
                )
            )
        await session.commit()


async def run_alerter() -> None:
    settings = get_settings()
    start_http_server(9103)
    redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)
    session_factory = get_async_session_factory()
    alarm_mgr = AlarmManager(redis_client)

    with contextlib.suppress(Exception):
        await redis_client.xgroup_create(STREAM_ALERTS, CONSUMER_GROUP, id="0", mkstream=True)

    stop_event = asyncio.Event()
    poll_task = asyncio.create_task(poll_telegram_updates(stop_event))
    last_repeat_check = 0.0

    logger.info("alerter service started, listening on %s", STREAM_ALERTS)
    try:
        while True:
            try:
                now_mono = time.monotonic()
                if now_mono - last_repeat_check >= 5.0:
                    last_repeat_check = now_mono
                    async with session_factory() as session:
                        await alarm_mgr.process_due_repeats(
                            session,
                            lambda a, st, is_final_cap_notice=False: dispatch_alarm_repeat(
                                session_factory,
                                redis_client,
                                a,
                                st,
                                is_final_cap_notice=is_final_cap_notice,
                            ),
                        )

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
    finally:
        stop_event.set()
        poll_task.cancel()
        with contextlib.suppress(Exception):
            await poll_task


if __name__ == "__main__":
    asyncio.run(run_alerter())

"""AlarmManager state machine for phone-grade repeat-until-ack alerting.

States:
    NEW -> NOTIFIED -> REPEATING -> ACKNOWLEDGED | SNOOZED | RESOLVED | EXPIRED

Single source of truth stored in Postgres/SQLite (`alarm_states`) and optionally
mirrored in Redis so acknowledgements from Telegram, ntfy, or the Dashboard
immediately stop repeats everywhere and survive service restarts.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from risk_engine.config import get_settings
from risk_engine.db import AlarmStateModel, AlertModel

logger = logging.getLogger(__name__)

VALID_ALARM_STATES = {
    "NEW",
    "NOTIFIED",
    "REPEATING",
    "ACKNOWLEDGED",
    "SNOOZED",
    "RESOLVED",
    "EXPIRED",
}

TERMINAL_ALARM_STATES = {"ACKNOWLEDGED", "RESOLVED", "EXPIRED"}

# Redis key prefixes for fast global mute & ack coordination across workers
_REDIS_MUTE_PREFIX = "defi:alarm:muted:"


class AlarmManager:
    """Manages repeat-until-ack lifecycle for Critical alarms."""

    def __init__(self, redis_client: Any | None = None) -> None:
        self.redis = redis_client

    @staticmethod
    def max_repeats_for_mode(data_source: str, requested_cap: int | None = None) -> int:
        """Demo mode is strictly capped at 2 repeats; Live uses configured cap."""
        settings = get_settings()
        base_cap = requested_cap if requested_cap is not None else settings.alarm_repeat_cap
        base_cap = max(1, min(base_cap, 30))
        if data_source == "demo":
            return min(base_cap, 2)
        return base_cap

    async def is_globally_muted(
        self,
        session: AsyncSession,
        data_source: str,
        now: datetime | None = None,
    ) -> bool:
        """Check whether 'Mute all' is active for the given data_source."""
        now = now or datetime.now(UTC)
        if self.redis is not None:
            try:
                val = await self.redis.get(f"{_REDIS_MUTE_PREFIX}{data_source}")
                if val:
                    until = datetime.fromisoformat(
                        val.decode() if isinstance(val, bytes) else str(val)
                    )
                    if until.tzinfo is None:
                        until = until.replace(tzinfo=UTC)
                    if until > now:
                        return True
            except Exception as exc:  # noqa: BLE001
                logger.debug("Redis mute check failed (falling back to DB): %s", exc)

        stmt = select(AlarmStateModel).where(
            AlarmStateModel.data_source == data_source,
            AlarmStateModel.muted_until.isnot(None),
            AlarmStateModel.muted_until > now,
        )
        res = await session.execute(stmt)
        return res.scalars().first() is not None

    async def mute_all(
        self,
        session: AsyncSession,
        data_source: str,
        minutes: int = 60,
        actor: str = "user",
        now: datetime | None = None,
    ) -> datetime:
        """Mute all repeating/non-critical alarms for `minutes` in the given mode."""
        now = now or datetime.now(UTC)
        until = now + timedelta(minutes=max(1, min(minutes, 1440)))
        if self.redis is not None:
            try:
                await self.redis.setex(
                    f"{_REDIS_MUTE_PREFIX}{data_source}",
                    max(60, minutes * 60),
                    until.isoformat(),
                )
            except Exception as exc:  # noqa: BLE001
                logger.debug("Redis mute setex failed: %s", exc)

        stmt = select(AlarmStateModel).where(AlarmStateModel.data_source == data_source)
        res = await session.execute(stmt)
        rows = list(res.scalars().all())
        for row in rows:
            row.muted_until = until
            row.updated_at = now
        if rows:
            await session.commit()
        logger.info("Muted %s alarms until %s by %s", data_source, until.isoformat(), actor)
        return until

    async def unmute_all(
        self,
        session: AsyncSession,
        data_source: str,
        now: datetime | None = None,
    ) -> None:
        """Clear global mute for the given data_source."""
        now = now or datetime.now(UTC)
        if self.redis is not None:
            try:
                await self.redis.delete(f"{_REDIS_MUTE_PREFIX}{data_source}")
            except Exception as exc:  # noqa: BLE001
                logger.debug("Redis unmute delete failed: %s", exc)

        stmt = select(AlarmStateModel).where(
            AlarmStateModel.data_source == data_source,
            AlarmStateModel.muted_until.isnot(None),
        )
        res = await session.execute(stmt)
        for row in res.scalars().all():
            row.muted_until = None
            row.updated_at = now
        await session.commit()

    async def register_critical_alarm(
        self,
        session: AsyncSession,
        alert: AlertModel,
        *,
        interval_minutes: int | None = None,
        max_repeats: int | None = None,
        telegram_message_ids: list[dict[str, Any]] | None = None,
        now: datetime | None = None,
    ) -> AlarmStateModel:
        """Create or reset an AlarmStateModel in NOTIFIED state and schedule first repeat."""
        settings = get_settings()
        now = now or datetime.now(UTC)
        interval = max(1, min(interval_minutes or settings.alarm_repeat_interval_minutes, 60))
        cap = self.max_repeats_for_mode(alert.data_source, max_repeats)
        next_at = now + timedelta(minutes=interval)

        existing = await session.get(AlarmStateModel, alert.id)
        if existing is None:
            alarm = AlarmStateModel(
                alert_id=alert.id,
                data_source=alert.data_source,
                severity=alert.severity,
                state="NOTIFIED",
                repeat_count=0,
                max_repeats=cap,
                interval_minutes=interval,
                next_repeat_at=next_at,
                telegram_message_ids=list(telegram_message_ids or []),
                updated_at=now,
            )
            session.add(alarm)
        else:
            existing.severity = alert.severity
            existing.state = "NOTIFIED"
            existing.repeat_count = 0
            existing.max_repeats = cap
            existing.interval_minutes = interval
            existing.next_repeat_at = next_at
            existing.acknowledged_by = None
            existing.acknowledged_at = None
            existing.snoozed_until = None
            if telegram_message_ids:
                existing.telegram_message_ids = list(telegram_message_ids)
            existing.updated_at = now
            alarm = existing

        await session.commit()
        await session.refresh(alarm)
        return alarm

    async def record_telegram_messages(
        self,
        session: AsyncSession,
        alert_id: int,
        message_refs: list[dict[str, Any]],
    ) -> None:
        """Append `{chat_id, message_id}` refs so repeats/acks can update or clean up."""
        alarm = await session.get(AlarmStateModel, alert_id)
        if alarm is None or not message_refs:
            return
        current = list(alarm.telegram_message_ids or [])
        current.extend(message_refs)
        # Keep at most last 20 message refs
        alarm.telegram_message_ids = current[-20:]
        alarm.updated_at = datetime.now(UTC)
        await session.commit()

    async def acknowledge_alarm(
        self,
        session: AsyncSession,
        alert_id: int,
        actor: str = "dashboard",
        data_source: str | None = None,
        now: datetime | None = None,
    ) -> AlarmStateModel | None:
        """Mark alarm & underlying AlertModel as ACKNOWLEDGED and halt all repeats."""
        now = now or datetime.now(UTC)
        alert = await session.get(AlertModel, alert_id)
        if alert is None:
            return None
        if data_source is not None and alert.data_source != data_source:
            return None

        alert.status = "acknowledged"
        alert.acknowledged_by = actor[:64]

        alarm = await session.get(AlarmStateModel, alert_id)
        if alarm is None:
            alarm = AlarmStateModel(
                alert_id=alert_id,
                data_source=alert.data_source,
                severity=alert.severity,
                state="ACKNOWLEDGED",
                repeat_count=0,
                max_repeats=self.max_repeats_for_mode(alert.data_source),
                interval_minutes=get_settings().alarm_repeat_interval_minutes,
                next_repeat_at=None,
                acknowledged_by=actor[:128],
                acknowledged_at=now,
                updated_at=now,
            )
            session.add(alarm)
        else:
            alarm.state = "ACKNOWLEDGED"
            alarm.next_repeat_at = None
            alarm.acknowledged_by = actor[:128]
            alarm.acknowledged_at = now
            alarm.updated_at = now

        await session.commit()
        await session.refresh(alarm)
        return alarm

    async def snooze_alarm(
        self,
        session: AsyncSession,
        alert_id: int,
        minutes: int = 30,
        actor: str = "dashboard",
        data_source: str | None = None,
        now: datetime | None = None,
    ) -> AlarmStateModel | None:
        """Snooze alarm & underlying AlertModel; stops repeats until snooze expires."""
        now = now or datetime.now(UTC)
        alert = await session.get(AlertModel, alert_id)
        if alert is None:
            return None
        if data_source is not None and alert.data_source != data_source:
            return None

        until = now + timedelta(minutes=max(1, min(minutes, 1440)))
        alert.status = "snoozed"
        alert.snoozed_until = until

        alarm = await session.get(AlarmStateModel, alert_id)
        if alarm is None:
            alarm = AlarmStateModel(
                alert_id=alert_id,
                data_source=alert.data_source,
                severity=alert.severity,
                state="SNOOZED",
                repeat_count=0,
                max_repeats=self.max_repeats_for_mode(alert.data_source),
                interval_minutes=get_settings().alarm_repeat_interval_minutes,
                snoozed_until=until,
                next_repeat_at=until,
                acknowledged_by=actor[:128],
                updated_at=now,
            )
            session.add(alarm)
        else:
            alarm.state = "SNOOZED"
            alarm.snoozed_until = until
            alarm.next_repeat_at = until
            alarm.updated_at = now

        await session.commit()
        await session.refresh(alarm)
        return alarm

    async def resolve_alarm(
        self,
        session: AsyncSession,
        alert_id: int,
        data_source: str | None = None,
        now: datetime | None = None,
    ) -> AlarmStateModel | None:
        """Mark alarm as RESOLVED (when hysteresis clears) and stop repeats."""
        now = now or datetime.now(UTC)
        alarm = await session.get(AlarmStateModel, alert_id)
        if alarm is None:
            return None
        if data_source is not None and alarm.data_source != data_source:
            return None
        if alarm.state in TERMINAL_ALARM_STATES:
            return alarm
        alarm.state = "RESOLVED"
        alarm.next_repeat_at = None
        alarm.updated_at = now
        await session.commit()
        await session.refresh(alarm)
        return alarm

    async def process_due_repeats(
        self,
        session: AsyncSession,
        send_repeat_fn: Any,
        *,
        data_source: str | None = None,
        now: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """Find alarms due for a repeat send, invoke `send_repeat_fn`, and advance state.

        `send_repeat_fn(alert, alarm, is_final_cap_notice)` is awaited for each due alarm.
        Returns a summary list of processed alarm events.
        """
        now = now or datetime.now(UTC)
        stmt = select(AlarmStateModel).where(
            AlarmStateModel.state.in_(["NOTIFIED", "REPEATING", "SNOOZED"]),
            AlarmStateModel.next_repeat_at.isnot(None),
            AlarmStateModel.next_repeat_at <= now,
        )
        if data_source is not None:
            stmt = stmt.where(AlarmStateModel.data_source == data_source)

        res = await session.execute(stmt)
        due_alarms = list(res.scalars().all())
        results: list[dict[str, Any]] = []

        for alarm in due_alarms:
            alert = await session.get(AlertModel, alarm.alert_id)
            if alert is None or alert.status in ("resolved", "acknowledged"):
                alarm.state = "ACKNOWLEDGED" if (alert and alert.status == "acknowledged") else "RESOLVED"
                alarm.next_repeat_at = None
                alarm.updated_at = now
                await session.commit()
                continue

            if alarm.state == "SNOOZED" and alarm.snoozed_until is not None:
                snoozed_until = alarm.snoozed_until
                if snoozed_until.tzinfo is None:
                    snoozed_until = snoozed_until.replace(tzinfo=UTC)
                if snoozed_until > now:
                    alarm.next_repeat_at = snoozed_until
                    await session.commit()
                    continue
                # Snooze expired — resume repeating
                alert.status = "active"
                alarm.snoozed_until = None

            if await self.is_globally_muted(session, alarm.data_source, now=now):
                alarm.next_repeat_at = now + timedelta(minutes=alarm.interval_minutes)
                alarm.updated_at = now
                await session.commit()
                results.append({"alert_id": alarm.alert_id, "action": "skipped_muted"})
                continue

            if alarm.repeat_count >= alarm.max_repeats:
                alarm.state = "EXPIRED"
                alarm.next_repeat_at = None
                alarm.updated_at = now
                await session.commit()
                try:
                    await send_repeat_fn(alert, alarm, is_final_cap_notice=True)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Final repeat notice failed for alert %s: %s", alarm.alert_id, exc)
                results.append(
                    {
                        "alert_id": alarm.alert_id,
                        "action": "expired",
                        "repeat_count": alarm.repeat_count,
                    }
                )
                continue

            alarm.repeat_count += 1
            is_final = alarm.repeat_count >= alarm.max_repeats
            alarm.state = "EXPIRED" if is_final else "REPEATING"
            alarm.next_repeat_at = None if is_final else now + timedelta(minutes=alarm.interval_minutes)
            alarm.updated_at = now
            await session.commit()

            try:
                await send_repeat_fn(alert, alarm, is_final_cap_notice=is_final)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Repeat send failed for alert %s: %s", alarm.alert_id, exc)

            results.append(
                {
                    "alert_id": alarm.alert_id,
                    "action": "final_repeat" if is_final else "repeat",
                    "repeat_count": alarm.repeat_count,
                }
            )

        return results

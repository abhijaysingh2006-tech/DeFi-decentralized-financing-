"""SQLAlchemy 2 database models and session factories."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.ext.asyncio import (
    AsyncAttrs,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from risk_engine.config import get_settings


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(AsyncAttrs, DeclarativeBase):
    """Declarative base for all application models."""


class PositionModel(Base):
    """Canonical lending position keyed by (chain_id, protocol_id, market_id, wallet_address)."""

    __tablename__ = "positions"

    chain_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    protocol_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    market_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    wallet_address: Mapped[str] = mapped_column(String(64), primary_key=True)

    collateral_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    debt_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    weighted_lt: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    health_factor: Mapped[float] = mapped_column(Float, nullable=False, default=999.0)
    hf_slope_per_hour: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    estimated_ttl_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    risk_tier: Mapped[str] = mapped_column(String(16), nullable=False, default="Safe")

    liquidation_prices: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False, default=dict)
    collaterals: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False, default=dict)
    debts: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False, default=dict)
    raw_state: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    last_block_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    data_source: Mapped[str] = mapped_column(String(16), primary_key=True, default="demo")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    __table_args__ = (
        Index("ix_positions_hf", "health_factor"),
        Index("ix_positions_protocol_tier", "protocol_id", "risk_tier"),
        Index("ix_positions_wallet", "wallet_address"),
    )


class EventModel(Base):
    """Idempotent on-chain or synthetic event log."""

    __tablename__ = "events"

    chain_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    block_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    tx_hash: Mapped[str] = mapped_column(String(80), primary_key=True)
    log_index: Mapped[int] = mapped_column(Integer, primary_key=True)

    protocol_id: Mapped[str] = mapped_column(String(32), nullable=False)
    market_id: Mapped[str] = mapped_column(String(64), nullable=False)
    wallet_address: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    reorged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    __table_args__ = (Index("ix_events_block_reorged", "chain_id", "block_number", "reorged"),)


class PositionTrajectoryModel(Base):
    """TimescaleDB hypertable storing sampled HF trajectories."""

    __tablename__ = "position_trajectories_ts"

    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    chain_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    protocol_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    market_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    wallet_address: Mapped[str] = mapped_column(String(64), primary_key=True)

    health_factor: Mapped[float] = mapped_column(Float, nullable=False)
    collateral_usd: Mapped[float] = mapped_column(Float, nullable=False)
    debt_usd: Mapped[float] = mapped_column(Float, nullable=False)


class OracleFeedModel(Base):
    """Oracle feed health state."""

    __tablename__ = "oracle_feeds"

    chain_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    feed_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    heartbeat_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=3600)
    deviation_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.01)
    decimals: Mapped[int] = mapped_column(Integer, nullable=False, default=8)

    spot_price: Mapped[float] = mapped_column(Float, nullable=False)
    twap_price: Mapped[float] = mapped_column(Float, nullable=False)
    dex_price: Mapped[float] = mapped_column(Float, nullable=False)
    dex_depth_usd: Mapped[float] = mapped_column(Float, nullable=False, default=10_000_000.0)
    staleness_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    deviation_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    l2_sequencer_up: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    severity: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    manipulation_suspected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    persisted_spread_ticks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    data_source: Mapped[str] = mapped_column(String(16), primary_key=True, default="demo")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class ProtocolMetricModel(Base):
    """Aggregated protocol/market risk metrics and composite score."""

    __tablename__ = "protocol_metrics"

    chain_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    protocol_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    market_id: Mapped[str] = mapped_column(String(64), primary_key=True)

    total_collateral_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    total_debt_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    utilization_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    composite_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    oracle_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    liquidity_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    concentration_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    cascade_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    near_liquidation_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    score_breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    hhi: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    top1_share: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    top5_share: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    top10_share: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    contagion_exposure_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    near_liquidation_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    position_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    data_source: Mapped[str] = mapped_column(String(16), primary_key=True, default="demo")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class AlertRuleModel(Base):
    """Alerting rule configuration."""

    __tablename__ = "alert_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    metric: Mapped[str] = mapped_column(String(64), nullable=False)
    operator: Mapped[str] = mapped_column(String(8), nullable=False)  # lt, lte, gt, gte, eq
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    clear_threshold: Mapped[float] = mapped_column(Float, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)  # info, warning, critical
    scope_type: Mapped[str] = mapped_column(String(16), nullable=False)  # protocol, market, wallet
    scope_value: Mapped[str] = mapped_column(String(64), nullable=False, default="*")
    channels: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    data_source: Mapped[str] = mapped_column(String(16), nullable=False, default="demo")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class AlertModel(Base):
    """Triggered or resolved alert instance."""

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rule_id: Mapped[int] = mapped_column(Integer, nullable=False)
    scope_key: Mapped[str] = mapped_column(String(128), nullable=False)
    dedup_key: Mapped[str] = mapped_column(String(192), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    message: Mapped[str] = mapped_column(Text, nullable=False)
    metric_value: Mapped[float] = mapped_column(Float, nullable=False)
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    acknowledged_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    data_source: Mapped[str] = mapped_column(String(16), nullable=False, default="demo")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class AlertDeliveryModel(Base):
    """Delivery attempts and dead-letter queue for outbound notifications."""

    __tablename__ = "alert_deliveries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_id: Mapped[int] = mapped_column(Integer, nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    data_source: Mapped[str] = mapped_column(String(16), nullable=False, default="demo")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class NotificationSettingsModel(Base):
    """Per-deployment notification routing, quiet hours, digest, and demo-external safety settings."""

    __tablename__ = "notification_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    routing: Mapped[dict[str, list[str]]] = mapped_column(JSON, nullable=False, default=dict)
    quiet_hours_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    quiet_hours_start: Mapped[str] = mapped_column(String(8), nullable=False, default="23:00")
    quiet_hours_end: Mapped[str] = mapped_column(String(8), nullable=False, default="07:00")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")
    digest_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    send_demo_external: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    escalation_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class PushSubscriptionModel(Base):
    """Stored Web Push VAPID browser subscription."""

    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    endpoint: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    p256dh: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    auth: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class AlarmStateModel(Base):
    """Persistent state machine per alert for repeat-until-ack phone & dashboard alarms."""

    __tablename__ = "alarm_states"

    alert_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    data_source: Mapped[str] = mapped_column(String(16), nullable=False, default="demo")
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="critical")
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="NEW")
    repeat_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_repeats: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    interval_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    next_repeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    telegram_message_ids: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    acknowledged_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    muted_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class SimulationJobModel(Base):
    """Async cascade simulation job."""

    __tablename__ = "simulation_jobs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    data_source: Mapped[str] = mapped_column(String(16), nullable=False, default="demo")
    params: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditLogModel(Base):
    """Audit trail for configuration and alert-rule changes."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    resource: Mapped[str] = mapped_column(String(128), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


def get_async_engine() -> AsyncEngine:
    settings = get_settings()
    if settings.database_url.startswith("sqlite"):
        return create_async_engine(settings.database_url)
    return create_async_engine(settings.database_url, pool_pre_ping=True, pool_size=10, max_overflow=20)


def get_async_session_factory() -> async_sessionmaker[AsyncSession]:
    engine = get_async_engine()
    return async_sessionmaker(engine, expire_on_commit=False)


def get_sync_session_factory() -> sessionmaker[Any]:
    settings = get_settings()
    engine = create_engine(settings.database_url_sync, pool_pre_ping=True)
    return sessionmaker(engine, expire_on_commit=False)

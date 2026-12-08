"""Initial schema with TimescaleDB hypertable, compression, continuous aggregates, and ponder schema.

Revision ID: 001_initial_schema
Revises:
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from risk_engine.config import get_settings

revision: str = "001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    settings = get_settings()
    ponder_schema = settings.ponder_schema

    # Separate schema for Ponder indexer tables
    op.execute(sa.text(f"CREATE SCHEMA IF NOT EXISTS {ponder_schema}"))

    op.create_table(
        "positions",
        sa.Column("chain_id", sa.Integer(), nullable=False),
        sa.Column("protocol_id", sa.String(length=32), nullable=False),
        sa.Column("market_id", sa.String(length=64), nullable=False),
        sa.Column("wallet_address", sa.String(length=64), nullable=False),
        sa.Column("collateral_usd", sa.Float(), nullable=False),
        sa.Column("debt_usd", sa.Float(), nullable=False),
        sa.Column("weighted_lt", sa.Float(), nullable=False),
        sa.Column("health_factor", sa.Float(), nullable=False),
        sa.Column("hf_slope_per_hour", sa.Float(), nullable=False),
        sa.Column("estimated_ttl_hours", sa.Float(), nullable=True),
        sa.Column("risk_tier", sa.String(length=16), nullable=False),
        sa.Column("liquidation_prices", sa.JSON(), nullable=False),
        sa.Column("collaterals", sa.JSON(), nullable=False),
        sa.Column("debts", sa.JSON(), nullable=False),
        sa.Column("raw_state", sa.JSON(), nullable=False),
        sa.Column("last_block_number", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("chain_id", "protocol_id", "market_id", "wallet_address"),
    )
    op.create_index("ix_positions_hf", "positions", ["health_factor"])
    op.create_index("ix_positions_protocol_tier", "positions", ["protocol_id", "risk_tier"])
    op.create_index("ix_positions_wallet", "positions", ["wallet_address"])

    op.create_table(
        "events",
        sa.Column("chain_id", sa.Integer(), nullable=False),
        sa.Column("block_number", sa.Integer(), nullable=False),
        sa.Column("tx_hash", sa.String(length=80), nullable=False),
        sa.Column("log_index", sa.Integer(), nullable=False),
        sa.Column("protocol_id", sa.String(length=32), nullable=False),
        sa.Column("market_id", sa.String(length=64), nullable=False),
        sa.Column("wallet_address", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("reorged", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("chain_id", "block_number", "tx_hash", "log_index"),
    )
    op.create_index("ix_events_block_reorged", "events", ["chain_id", "block_number", "reorged"])

    op.create_table(
        "position_trajectories_ts",
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("chain_id", sa.Integer(), nullable=False),
        sa.Column("protocol_id", sa.String(length=32), nullable=False),
        sa.Column("market_id", sa.String(length=64), nullable=False),
        sa.Column("wallet_address", sa.String(length=64), nullable=False),
        sa.Column("health_factor", sa.Float(), nullable=False),
        sa.Column("collateral_usd", sa.Float(), nullable=False),
        sa.Column("debt_usd", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("ts", "chain_id", "protocol_id", "market_id", "wallet_address"),
    )

    op.create_table(
        "oracle_feeds",
        sa.Column("chain_id", sa.Integer(), nullable=False),
        sa.Column("feed_id", sa.String(length=64), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("heartbeat_seconds", sa.Integer(), nullable=False),
        sa.Column("deviation_threshold", sa.Float(), nullable=False),
        sa.Column("decimals", sa.Integer(), nullable=False),
        sa.Column("spot_price", sa.Float(), nullable=False),
        sa.Column("twap_price", sa.Float(), nullable=False),
        sa.Column("dex_price", sa.Float(), nullable=False),
        sa.Column("dex_depth_usd", sa.Float(), nullable=False),
        sa.Column("staleness_seconds", sa.Float(), nullable=False),
        sa.Column("deviation_pct", sa.Float(), nullable=False),
        sa.Column("l2_sequencer_up", sa.Boolean(), nullable=False),
        sa.Column("severity", sa.Float(), nullable=False),
        sa.Column("manipulation_suspected", sa.Boolean(), nullable=False),
        sa.Column("persisted_spread_ticks", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("chain_id", "feed_id"),
    )

    op.create_table(
        "protocol_metrics",
        sa.Column("chain_id", sa.Integer(), nullable=False),
        sa.Column("protocol_id", sa.String(length=32), nullable=False),
        sa.Column("market_id", sa.String(length=64), nullable=False),
        sa.Column("total_collateral_usd", sa.Float(), nullable=False),
        sa.Column("total_debt_usd", sa.Float(), nullable=False),
        sa.Column("utilization_pct", sa.Float(), nullable=False),
        sa.Column("composite_score", sa.Float(), nullable=False),
        sa.Column("oracle_score", sa.Float(), nullable=False),
        sa.Column("liquidity_score", sa.Float(), nullable=False),
        sa.Column("concentration_score", sa.Float(), nullable=False),
        sa.Column("cascade_score", sa.Float(), nullable=False),
        sa.Column("near_liquidation_score", sa.Float(), nullable=False),
        sa.Column("score_breakdown", sa.JSON(), nullable=False),
        sa.Column("hhi", sa.Float(), nullable=False),
        sa.Column("top1_share", sa.Float(), nullable=False),
        sa.Column("top5_share", sa.Float(), nullable=False),
        sa.Column("top10_share", sa.Float(), nullable=False),
        sa.Column("contagion_exposure_usd", sa.Float(), nullable=False),
        sa.Column("near_liquidation_count", sa.Integer(), nullable=False),
        sa.Column("position_count", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("chain_id", "protocol_id", "market_id"),
    )

    op.create_table(
        "alert_rules",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("metric", sa.String(length=64), nullable=False),
        sa.Column("operator", sa.String(length=8), nullable=False),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("clear_threshold", sa.Float(), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("scope_type", sa.String(length=16), nullable=False),
        sa.Column("scope_value", sa.String(length=64), nullable=False),
        sa.Column("channels", sa.JSON(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "alerts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("rule_id", sa.Integer(), nullable=False),
        sa.Column("scope_key", sa.String(length=128), nullable=False),
        sa.Column("dedup_key", sa.String(length=192), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("metric_value", sa.Float(), nullable=False),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("acknowledged_by", sa.String(length=64), nullable=True),
        sa.Column("snoozed_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_alerts_dedup_key", "alerts", ["dedup_key"])

    op.create_table(
        "alert_deliveries",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("alert_id", sa.Integer(), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "simulation_jobs",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("actor", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("resource", sa.String(length=128), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    # Enable TimescaleDB hypertable, compression, retention, and continuous aggregates
    # Continuous aggregates require autocommit block outside transaction.
    with op.get_context().autocommit_block():
        op.execute(sa.text("CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE"))
        op.execute(
            sa.text(
                "SELECT create_hypertable('position_trajectories_ts', 'ts', "
                "chunk_time_interval => INTERVAL '1 day', if_not_exists => TRUE)"
            )
        )
        op.execute(
            sa.text(
                "ALTER TABLE position_trajectories_ts SET ("
                "timescaledb.compress, "
                "timescaledb.compress_segmentby = 'chain_id,protocol_id,market_id,wallet_address'"
                ")"
            )
        )
        op.execute(
            sa.text(
                f"SELECT add_compression_policy('position_trajectories_ts', "
                f"INTERVAL '{settings.timescale_compression_days} days', if_not_exists => TRUE)"
            )
        )
        op.execute(
            sa.text(
                f"SELECT add_retention_policy('position_trajectories_ts', "
                f"INTERVAL '{settings.timescale_retention_days} days', if_not_exists => TRUE)"
            )
        )

        for label, bucket in [("1m", "1 minute"), ("5m", "5 minutes"), ("1h", "1 hour")]:
            op.execute(
                sa.text(
                    f"""
                    CREATE MATERIALIZED VIEW IF NOT EXISTS position_trajectories_{label}
                    WITH (timescaledb.continuous) AS
                    SELECT
                        time_bucket('{bucket}', ts) AS bucket,
                        chain_id,
                        protocol_id,
                        market_id,
                        AVG(health_factor) AS avg_hf,
                        MIN(health_factor) AS min_hf,
                        SUM(collateral_usd) AS sum_collateral_usd,
                        SUM(debt_usd) AS sum_debt_usd
                    FROM position_trajectories_ts
                    GROUP BY bucket, chain_id, protocol_id, market_id
                    WITH NO DATA
                    """
                )
            )


def downgrade() -> None:
    op.drop_table("audit_logs")
    op.drop_table("simulation_jobs")
    op.drop_table("alert_deliveries")
    op.drop_index("ix_alerts_dedup_key", table_name="alerts")
    op.drop_table("alerts")
    op.drop_table("alert_rules")
    op.drop_table("protocol_metrics")
    op.drop_table("oracle_feeds")
    op.drop_table("position_trajectories_ts")
    op.drop_index("ix_events_block_reorged", table_name="events")
    op.drop_table("events")
    op.drop_index("ix_positions_wallet", table_name="positions")
    op.drop_index("ix_positions_protocol_tier", table_name="positions")
    op.drop_index("ix_positions_hf", table_name="positions")
    op.drop_table("positions")

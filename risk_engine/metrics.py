"""Prometheus metrics for the DeFi Protocol Risk Engine."""

from prometheus_client import Counter, Gauge, Histogram

HOT_PATH_LATENCY_SECONDS = Histogram(
    "risk_hot_path_latency_seconds",
    "Latency of incremental hot-path event processing",
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

WARM_BATCH_DURATION_SECONDS = Histogram(
    "risk_warm_batch_duration_seconds",
    "Duration of warm-path batch aggregation",
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 15.0, 30.0),
)

COLD_CASCADE_DURATION_SECONDS = Histogram(
    "risk_cold_cascade_duration_seconds",
    "Duration of cold-path cascade simulation",
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

EVENTS_PROCESSED_TOTAL = Counter(
    "risk_events_processed_total",
    "Total events processed by risk-hot",
    ["protocol_id", "event_type"],
)

ALERTS_EMITTED_TOTAL = Counter(
    "risk_alerts_emitted_total",
    "Total alerts emitted by severity",
    ["severity", "status"],
)

TRACKED_POSITIONS_GAUGE = Gauge(
    "risk_tracked_positions",
    "Number of tracked positions per protocol",
    ["protocol_id"],
)

COMPOSITE_SCORE_GAUGE = Gauge(
    "risk_composite_score",
    "Latest composite risk score (0-100) per protocol",
    ["protocol_id"],
)

RPC_BLOCK_LAG = Gauge(
    "risk_rpc_block_lag",
    "Current Ethereum block lag behind chain head",
)

RPC_429_TOTAL = Counter(
    "risk_rpc_429_total",
    "Total HTTP 429 rate-limit responses from RPC providers",
)

BOOTSTRAP_PROGRESS_PCT = Gauge(
    "risk_bootstrap_progress_pct",
    "Live bootstrap scan completion percentage",
)

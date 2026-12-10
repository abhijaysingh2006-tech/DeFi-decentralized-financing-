"""Prometheus metrics for the Risk Copilot Agent."""

from prometheus_client import Counter, Histogram

AGENT_REQUESTS_TOTAL = Counter(
    "agent_requests_total",
    "Total chat requests handled by Risk Copilot",
    ["provider", "status"],
)

AGENT_MODE_REQUESTS_TOTAL = Counter(
    "agent_mode_requests_total",
    "Total chat requests by engine, provider, and data_source",
    ["engine", "provider", "data_source", "status"],
)

AGENT_LATENCY_SECONDS = Histogram(
    "agent_latency_seconds",
    "End-to-end latency of Risk Copilot responses",
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 20.0),
)

AGENT_TOOL_CALLS_TOTAL = Counter(
    "agent_tool_calls_total",
    "Total tool invocations by Risk Copilot",
    ["tool_name", "status"],
)

AGENT_FALLBACKS_TOTAL = Counter(
    "agent_fallbacks_total",
    "Total fallbacks to offline provider",
    ["from_provider", "reason"],
)

AGENT_TOKENS_TOTAL = Counter(
    "agent_tokens_total",
    "Approximate tokens processed by Risk Copilot",
    ["provider", "direction"],
)

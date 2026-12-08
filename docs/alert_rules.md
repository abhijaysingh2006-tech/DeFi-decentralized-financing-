# Alert Rules, Deduplication & Hysteresis

## Rule Schema
- `metric`: `health_factor`, `composite_score`, or `oracle_severity`
- `operator`: `lt`, `lte`, `gt`, `gte`, `eq`
- `threshold`: value that triggers the alert
- `clear_threshold`: value that resolves the alert (hysteresis prevents flapping)
- `severity`: `info`, `warning`, `critical`
- `scope_type` / `scope_value`: `protocol`, `market`, or `wallet`

## Deduplication & Escalation
- **Dedup key**: `(rule_id, scope_key)`
- **Cooldown**: Stored in Redis (`alert:cooldown:{dedup_key}`) with per-severity TTL (`info=300s`, `warning=120s`, `critical=60s`).
- **Escalation Bypass**: If severity increases (`info -> warning -> critical`), cooldown is bypassed immediately.
- **Dead-Letter Queue**: Outbound channels (HMAC Webhook, Discord, Telegram, PagerDuty) retry 3x with exponential backoff before recording `status='dlq'` in `alert_deliveries`.

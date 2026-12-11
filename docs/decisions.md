# Architecture & Design Decisions

1. **Multi-Chain Primary Keys**: Every position key includes `(chain_id, protocol_id, market_id, wallet_address)` and every event includes `(chain_id, block_number, tx_hash, log_index)` so multi-chain expansion requires zero schema migrations.
2. **Custom CSS Grid Heatmap**: Built directly with CSS Grid + Tailwind instead of Chart.js for crisp accessibility, keyboard navigation, and cell-level explainability clicks.
3. **Write-Volume Control**: `position_trajectories_ts` only appends when `|HF_new - HF_prev| > 0.01` or `300s` have elapsed, paired with 7-day TimescaleDB compression and 1m/5m/1h continuous aggregates.
4. **Cascade Termination**: DEX price impact functions are strictly monotonic and bounded in `[0, 0.95)`, guaranteeing convergence within `max_iterations`.
5. **Zero-Config Demo Mode**: `DATA_MODE=demo` requires no RPC keys or external APIs; `demo-feeder` seeds 20k positions and replays historical stress events on demand.
6. **Strict Mode Isolation (`data_source`)**: `positions`, `protocol_metrics`, `oracle_feeds`, and `alerts` carry a `data_source` (`demo` | `live`) column so every query filters on active `DATA_MODE` and demo/live rows never mix.
7. **Adaptive `getLogs` Starting Range**: Default `GETLOGS_MAX_BLOCK_RANGE=10` matches Alchemy free-tier limits while automatically shrinking/growing on provider feedback.

8. **Per-Request Mode View (`X-Data-Mode` / `?mode=`)**: `DATA_MODE` in `.env` sets the server default, while every API, SSE (`/v1/stream?mode=`), and Risk Copilot request resolves `live` or `demo` per request via `X-Data-Mode` header or `?mode=` query parameter. Both datasets coexist in isolated `data_source` rows so presenters can switch Live <-> Demo in <2s without restarting services or mixing data.

9. **LLM Integration & Safe SQL (`agent/sql_query.py`)**: `AGENT_ENGINE` defaults to `llm` when `LLM_API_KEY` is configured and falls back via a 60s circuit breaker to `rules` (`OfflineProvider`). `query_data` only allows single-statement `SELECT` queries on 4 allowlisted tables, injects `data_source = :data_source`, and caps `LIMIT <= 500` with a 3s timeout.

10. **In-App Alarm & Outbound Alerting (`alerter/adapters.py`, `web/src/hooks/useAlarm.tsx`)**: All channel secrets live exclusively in `.env` and are redacted in logs. Demo alerts stay in-app unless `send_demo_external` is explicitly enabled, and outbound webhook/ntfy URLs enforce `https://` with private-IP SSRF blocking.

11. **Phone-Grade Repeat-Until-Ack (`alerter/alarm_manager.py`, `alerter/telegram_bot.py`)**: Persists `AlarmStateModel` in Postgres/SQLite so restarts never lose or duplicate active alarms; uses Telegram long-polling by default so no public URL is required; caps Demo external repeats at 2; and protects inline/ntfy callback buttons with compact HMAC-SHA256 expiring single-use tokens (`<= 64` bytes for Telegram `callback_data`).

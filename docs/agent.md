# Risk Copilot (`/agent`) Architecture & Operations

## Overview
Risk Copilot is a mode-aware, tool-grounded DeFi lending risk assistant running on port `8001` (`agent/main.py`). It supports both free-form LLM reasoning (`AGENT_ENGINE=llm`) and deterministic offline routing (`AGENT_ENGINE=rules`) as an automatic fallback.

## Configuration (`.env`)
- `AGENT_ENGINE`: `llm` | `rules` (auto-defaults to `llm` when `LLM_API_KEY` is present).
- `LLM_PROVIDER`: `gemini` | `groq` | `openrouter` | `openai_compatible` | `anthropic` | `ollama`.
- `LLM_API_KEY`: Stored **only** in `.env` (git-ignored). Redacted automatically in all logs and errors (`key=***` / `***`).
- `LLM_MODEL`, `LLM_BASE_URL`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_TOKENS`, `LLM_TEMPERATURE`.

## Mode-Aware Tool Calling
- Every chat request passes `X-Data-Mode: live|demo` (from the UI toggle).
- The agent passes `data_mode` to every read-only tool (`get_overview_heatmap`, `get_protocol_summary`, `compare_protocols`, `search_positions`, `top_borrowers`, `get_wallet_summary`, `get_oracle_deviations`, `run_cascade_simulation`, `explain_score`, `get_history`, `get_recent_liquidations`, `get_alerts`, `get_alert_rules`, `get_changes_last_24h`, `lookup_glossary`, `get_mode_status`, `query_data`, `render_chart`, `render_table`).
- `query_data` (`agent/sql_query.py`) validates read-only `SELECT` queries against allowlisted tables (`positions`, `oracle_feeds`, `protocol_metrics`, `alerts`), caps `LIMIT <= 500`, enforces a 3s timeout, and injects `data_source = :data_source`.
- Write proposals (`create_alert_rule`, `snooze_alert`, `run_demo_crash`) never execute directly and render confirmation cards; `run_demo_crash` is disabled and hidden in Live mode.

## Safety, Grounding & Fallback
- **Grounding**: Numbers in LLM answers are verified against tool outputs from the same turn (with 1-retry regeneration before selective `[unverified]` flagging).
- **Prompt Injection & Secret Detection**: Tool outputs are wrapped in `<UNTRUSTED_DATA>` delimiters; private keys/seed phrases are refused and redacted before storage or logging.
- **Circuit Breaker**: After repeated LLM failures/timeouts/429s, a 60s circuit breaker switches automatically to Basic mode (`rules`) with a calm notice.

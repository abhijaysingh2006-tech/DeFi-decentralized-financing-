# DeFi Protocol Risk Engine

A real-time on-chain risk monitoring platform for DeFi lending protocols (**Aave v3**, **Compound v3**, **MakerDAO / Sky**, and **Morpho Blue**). Built with a zero-config **Demo Mode** (20,000 synthetic positions + historical stress-event replay) and a **Live Mode** powered by Ponder + viem.

> **Disclaimer**: This software is for **risk analytics and educational/monitoring purposes only** and does **not** constitute financial, investment, or trading advice.

---

## Architecture

```mermaid
flowchart LR
    subgraph Ingestion
        IDX[indexer: TS + Ponder + viem]
        DEMO[demo-feeder: 20k positions + replay]
    end

    IDX -->|stream:events| REDIS[(Redis Streams)]
    DEMO -->|stream:events| REDIS

    REDIS --> HOT[risk-hot: <3s incremental]
    HOT -->|positions & trajectories| TSDB[(PostgreSQL 16 + TimescaleDB)]
    HOT -->|stream:alerts| REDIS
    HOT -->|stream:updates| REDIS

    TSDB --> BATCH[risk-batch: Warm 20s / Cold 5m]
    BATCH -->|protocol_metrics & cascades| TSDB
    BATCH -->|cached cascades| REDIS

    REDIS --> ALERTER[alerter: Dedup / Hysteresis / DLQ]
    ALERTER -->|Webhook HMAC, Discord, Telegram, PagerDuty| EXT[External Channels]

    TSDB --> API[api: FastAPI /v1 + SSE]
    REDIS --> API
    API --> WEB[web: React + Vite + Tailwind]

    API --> PROM[Prometheus]
    HOT --> PROM
    BATCH --> PROM
    ALERTER --> PROM
    PROM --> GRAF[Grafana]
```

---

## 5-Minute Quickstart (Demo Mode — Zero API Keys)

1. Copy the example environment file:
   ```bash
   cp .env.example .env
   ```
2. Start the entire 11-service stack:
   ```bash
   docker compose up --build -d
   ```
3. Open the web dashboard within 60 seconds:
   - **Web UI**: http://localhost:5173
   - **API OpenAPI Docs**: http://localhost:8000/docs
   - **Grafana**: http://localhost:3001 (`admin` / `admin`)
   - **Prometheus**: http://localhost:9090

4. **Test a Market Crash**: Go to **Settings** in the Web UI and click **"Simulate a market crash"**. Watch alerts appear in the Alert Center within 3 seconds and run a Cascade Simulation in under 5 seconds.

---

## Switching to Live Mode

1. Edit `.env` and set:
   ```env
   DATA_MODE=live
   RPC_URL_ETHEREUM=https://eth-mainnet.g.alchemy.com/v2/YOUR_KEY
   # Optional L2s:
   RPC_URL_ARBITRUM=
   RPC_URL_BASE=
   ```
2. Restart the stack:
   ```bash
   docker compose up -d
   ```

---

## Adding a New Protocol Adapter

1. Create a new adapter in `risk_engine/adapters/<protocol>.py` subclassing `ProtocolAdapter` (`risk_engine/adapters/base.py`).
2. Implement `to_position(raw_state, prices) -> Position` using `Decimal` at ingestion boundaries.
3. Register the adapter in `risk_engine/adapters/__init__.py` (`ADAPTERS` dict).
4. Add event ABI & decoder in `indexer/src/decoders.ts`.
5. Document the exact formulas in `docs/protocols.md` and add golden tests in `tests/test_adapters.py`.

---

## Documentation
- [Protocol Formulas & Adapter Math](docs/protocols.md)
- [Performance & Latency Benchmarks](docs/performance.md)
- [Alert Rules, Dedup & Hysteresis](docs/alert_rules.md)
- [API Usage](docs/api.md)
- [Operations Runbook](docs/runbook.md)
- [Design Decisions](docs/decisions.md)

## Known Limitations
- Demo Mode generates synthetic log-normal positions and random-walk prices rather than live mainnet state.
- Cascade DEX slippage models constant-product (Uniswap v2), concentrated (Uniswap v3 approx), and StableSwap (Curve) curves without cross-DEX arbitrage routing.
- Historical replay scenarios use stylized multi-step shocks rather than tick-by-tick archival mempool replays.

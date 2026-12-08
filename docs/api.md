# API Usage Guide

Interactive OpenAPI docs are available at `http://localhost:8000/docs`.

## Authentication
Pass `X-API-Key: <key>` (or `?api_key=<key>` for SSE `/v1/stream`).
Default dev keys in `.env.example`:
- `dev-admin-key`: scopes `read, simulate, admin`
- `dev-read-key`: scope `read`

## Key Endpoints
- `GET /v1/protocols/heatmap` — Ecosystem risk heatmap + headline
- `GET /v1/protocols/{id}/summary` — Protocol metrics & explainable composite score breakdown
- `GET /v1/protocols/{id}/positions` — Paginated, sortable positions watchlist
- `GET /v1/positions/{chain}/{protocol}/{wallet}` — Wallet inspector & liquidation prices
- `POST /v1/simulations/cascade` — Start async cascade simulation
- `GET /v1/oracles/deviations` — Oracle staleness & DEX spread monitor
- `GET/POST/PATCH /v1/alert-rules` — Manage alert rules
- `GET /v1/alerts`, `POST /v1/alerts/{id}/ack` — Alert Center
- `GET /v1/stream` — Server-Sent Events live stream

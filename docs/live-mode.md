# Live Mode Setup & Operations Guide

## 5-Step Setup (Ethereum Mainnet)
1. Copy `.env.example` to `.env` (`.env` is git-ignored; never commit real keys).
2. Set `DATA_MODE=live` and paste your Alchemy URLs in `.env`:
   ```env
   DATA_MODE=live
   RPC_URL_HTTP=https://eth-mainnet.g.alchemy.com/v2/<YOUR_KEY>
   RPC_URL_WS=wss://eth-mainnet.g.alchemy.com/v2/<YOUR_KEY>
   RPC_URL_HTTP_FALLBACK=https://ethereum-rpc.publicnode.com
   CHAIN_ID=1
   ```
3. Verify connectivity before starting the stack:
   ```bash
   make live-check
   ```
4. Launch the stack:
   ```bash
   docker compose up --build -d
   ```
5. Monitor sync progress at **http://localhost:5173/status**.

## Expected Sync Times
- **Free Tier (`GETLOGS_MAX_BLOCK_RANGE=10`, `RPC_MAX_REQUESTS_PER_SEC=10`)**:
  - Preflight & Chainlink verification: `< 5 seconds`
  - 7-day bootstrap (~50,400 blocks): ~10–15 minutes (resumable; UI shows live `%` progress)
  - Incremental head tracking: `< 4 seconds` per new block

## Troubleshooting
- **HTTP 401 Unauthorized**: Check that your Alchemy key in `.env` has no trailing spaces and is enabled for Ethereum Mainnet.
- **HTTP 429 Rate Limited**: The indexer automatically fails over to `RPC_URL_HTTP_FALLBACK` and applies exponential backoff. Lower `RPC_MAX_REQUESTS_PER_SEC` (e.g. `5`) if needed.
- **Block Range Exceeded**: Alchemy free tier restricts `eth_getLogs` to 10 blocks. The adaptive range shrinks automatically on any range error.

## Key Rotation
Update `RPC_URL_HTTP` and `RPC_URL_WS` in `.env` and restart only the `indexer` container:
```bash
docker compose up -d --no-deps indexer
```


## Instant Live <-> Demo Presenter Toggle
- Use the top-bar **`[ Live | Demo ]`** segmented switch (or press **`Alt+D`**) to switch views without restarting or reloading.
- The active view is persisted in `localStorage` and `?mode=live|demo` in the URL, and sent to all API and Risk Copilot endpoints via `X-Data-Mode`.
- Demo-only presenter actions (**Simulate market crash**, **Reset demo**, **Demo tour**) are visible only in Demo mode and never affect Live data.

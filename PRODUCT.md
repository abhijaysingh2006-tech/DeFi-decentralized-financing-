# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **DeFi borrowers & wallet holders**: Check wallet Health Factor, liquidation price buffers, and 15% ETH drop safety without connecting a wallet or signing transactions.
- **Risk analysts & protocol operators**: Monitor ecosystem composite risk scores, oracle staleness/deviation, whale concentration, and multi-round liquidation cascades.
- **Presenters & evaluators**: Switch instantaneously between **Live** Ethereum mainnet data and **Demo** synthetic/historical crash scenarios in one click (`Alt+D`).

## Product Purpose

DeFi Protocol Risk Engine is a real-time risk monitoring, liquidation cascade simulation, alerting, and grounded Risk Copilot platform covering Aave v3, Compound v3, MakerDAO/Sky, and Morpho Blue. Success means a visitor can answer *"Is the market safe right now?"*, inspect any wallet or protocol, stress-test market crashes, and switch Live <-> Demo views in under 2 seconds with zero data mixing.

## Positioning

Unlike static DeFi analytics dashboards or wallet-connect-gated trackers, DeFi Protocol Risk Engine combines:
1. Strict per-request **Live vs Demo** dataset isolation (`X-Data-Mode` / `?mode=`) with zero restarts or data leakage.
2. Plain-English risk narratives and Beginner/Advanced progressive disclosure alongside institutional metrics (HHI, composite breakdown, DEX slippage cascades).
3. A tool-grounded **Risk Copilot** that verifies numbers, redacts secrets, and requires explicit confirmation for write proposals.

## Operating Context

- **Frontend**: React 18 + TypeScript + Vite + Tailwind CSS + TanStack Query + Recharts (`web/`).
- **Backend API & Copilot**: FastAPI (`api/` on `:8000`, `agent/` on `:8001`), backed by TimescaleDB/PostgreSQL or local SQLite (`local_demo.db`) and optional Redis.
- **On-Chain Sync**: Alchemy Ethereum Mainnet RPC (`risk_engine/live_sync.py`, `indexer/`) with automatic RPC key redaction.

## Capabilities and Constraints

- Strictly read-only public blockchain inspection; never requests private keys, seed phrases, or wallet signatures.
- RPC API keys live only in `.env` (git-ignored) and are redacted in all logs (`https://eth-mainnet.g.alchemy.com/v2/***`).
- Demo Mode must work with zero API keys; Live Mode requires a valid Alchemy mainnet key.
- Preset crash simulations (`Simulate market crash`, `Reset demo`, `Demo tour`) are strictly scoped to Demo Mode and hidden in Live Mode.

## Product Principles

1. **Mode Honesty**: Always surface whether data is Live (with block number, lag, and coverage) or Demo (sample data).
2. **Plain English First**: Lead every page with a concise, plain-language risk summary before dense tables.
3. **Zero Silent Failures**: Show loading skeletons, explicit empty states, and 1-click recovery actions (such as switching modes when an entity exists only in the other dataset).
4. **Grounded Intelligence**: Risk Copilot answers strictly from live or demo tool outputs and never fabricates unverified numbers.

## Accessibility & Inclusion

- Keyboard-operable navigation (`Alt+D` toggles Live/Demo, `Ctrl+K` opens Command Palette, `Escape` closes modals).
- Minimum `44px` tap targets on the top-bar Live/Demo radio switch, visible `2px` `:focus-visible` outlines, `aria-live="polite"` mode announcements, and `prefers-reduced-motion` support.
- English (`EN`) and Hindi (`हि`) localization for mode controls and presenter states.

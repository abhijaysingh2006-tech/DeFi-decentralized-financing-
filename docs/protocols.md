# Protocol Adapter Formulas & Math

All adapters convert raw on-chain or synthetic state into a canonical `Position`:
`{chain_id, protocol_id, market_id, wallet_address, collateral_usd, debt_usd, weighted_lt, health_factor, liquidation_price_by_asset}`.

At ingestion, `Decimal` is used for integer/fixed-point arithmetic (`RAY = 10^27`, `WAD = 10^18`), then converted to `float64` (relative tolerance `<= 1e-9`) for vectorized risk math.

## 1. Aave v3 (`AaveV3Adapter`)
- **Scaled Collateral**: `actual_collateral = (scaled_atoken_balance * liquidity_index) / (RAY * 10^decimals)`
- **Scaled Debt**: `actual_debt = (scaled_variable_debt * variable_borrow_index) / (RAY * 10^decimals)`
- **eMode**: If `emode_category_id > 0` and `reserve.emode_category_id == user.emode_category_id`, override `liquidation_threshold` with `emode_lt` (e.g., `0.95` for ETH-correlated eMode) and `liquidation_bonus` with `emode_liquidation_bonus`.
- **Close Factor**: `0.5` when `HF >= 0.95`, `1.0` when `HF < 0.95`.

## 2. Compound v3 / Comet (`CompoundV3Adapter`)
- Single base borrow asset (`borrow_balance / 10^base_decimals * base_price`).
- Each collateral asset uses `liquidate_collateral_factor` as its `LT`.
- **Absorb Liquidation**: `close_factor = 1.0`, `liquidation_bonus = 1.0 - liquidation_factor`.

## 3. MakerDAO / Sky (`MakerAdapter`)
- `collateral_usd = (ink / WAD) * price`
- `debt_usd = (art / WAD) * (rate / RAY)`
- `LT = 1 / liquidation_ratio` (e.g. `1 / 1.45 = 0.6897`).
- **Clipper Dutch Auction**: `close_factor = 1.0`, `liquidation_bonus = chop - 1.0` (e.g. `1.13 - 1.0 = 0.13`).

## 4. Morpho Blue (`MorphoBlueAdapter`)
- **Virtual Share Protection**:
  `borrow_assets = borrow_shares * (total_borrow_assets + 1) / (total_borrow_shares + 10^6)`
- `LT = lltv` (per-market Loan-to-Liquidation-Value).
- **Liquidation Incentive Factor (LIF)**:
  `LIF = min(1.15, 1 / (1 - 0.3 * (1 - LLTV)))`, `liquidation_bonus = LIF - 1.0`.

"""Morpho Blue protocol adapter (per-market LLTV & share accounting)."""

from decimal import Decimal
from typing import Any

from risk_engine.adapters.base import (
    INF_HF,
    Position,
    ProtocolAdapter,
    compute_liquidation_prices,
)

VIRTUAL_SHARES = Decimal("1000000")
VIRTUAL_ASSETS = Decimal("1")


class MorphoBlueAdapter(ProtocolAdapter):
    """Converts Morpho Blue isolated market position (LLTV + share math) to Position."""

    protocol_id = "morpho_blue"

    def to_position(
        self,
        raw_state: dict[str, Any],
        prices: dict[str, float],
    ) -> Position:
        chain_id = int(raw_state["chain_id"])
        market_id = str(raw_state.get("market_id", "morpho_wsteth_usdc"))
        wallet = str(raw_state["wallet_address"])

        col_sym = str(raw_state.get("collateral_symbol", "wstETH"))
        loan_sym = str(raw_state.get("loan_symbol", "USDC"))
        col_decimals = int(raw_state.get("collateral_decimals", 18))
        loan_decimals = int(raw_state.get("loan_decimals", 6))

        collateral_raw = Decimal(str(raw_state.get("collateral", "0")))
        borrow_shares = Decimal(str(raw_state.get("borrow_shares", "0")))
        total_borrow_assets = Decimal(str(raw_state.get("total_borrow_assets", "0")))
        total_borrow_shares = Decimal(str(raw_state.get("total_borrow_shares", "0")))

        # Morpho Blue share-to-asset conversion with virtual shares/assets
        if borrow_shares > 0:
            borrow_assets = (
                borrow_shares * (total_borrow_assets + VIRTUAL_ASSETS)
            ) / (total_borrow_shares + VIRTUAL_SHARES)
        else:
            borrow_assets = Decimal("0")

        col_price = Decimal(str(prices.get(col_sym, raw_state.get("collateral_price_usd", 0.0))))
        loan_price = Decimal(str(prices.get(loan_sym, raw_state.get("loan_price_usd", 1.0))))

        col_usd = (collateral_raw / (Decimal(10) ** col_decimals)) * col_price
        debt_usd = (borrow_assets / (Decimal(10) ** loan_decimals)) * loan_price

        lltv = Decimal(str(raw_state.get("lltv", "0.86")))
        if lltv > Decimal("1"):  # WAD-scaled LLTV
            lltv = lltv / Decimal("1e18")

        # Morpho LIF (Liquidation Incentive Factor) = min(1.15, 1 / (1 - 0.3 * (1 - LLTV)))
        lltv_f = min(0.99, max(0.01, float(lltv)))
        lif = min(1.15, 1.0 / (1.0 - 0.3 * (1.0 - lltv_f)))
        liq_bonus = max(0.0, lif - 1.0)

        col_f = float(col_usd)
        debt_f = float(debt_usd)
        collaterals_usd = {col_sym: col_f} if col_f > 0 else {}
        debts_usd = {loan_sym: debt_f} if debt_f > 0 else {}
        asset_lt = {col_sym: lltv_f} if col_f > 0 else {}

        hf = float((col_usd * lltv) / debt_usd) if debt_usd > 0 else INF_HF
        liq_prices = compute_liquidation_prices(collaterals_usd, asset_lt, debt_f, prices)

        return Position(
            chain_id=chain_id,
            protocol_id=self.protocol_id,
            market_id=market_id,
            wallet_address=wallet,
            collateral_usd=col_f,
            debt_usd=debt_f,
            weighted_lt=lltv_f,
            health_factor=min(INF_HF, max(0.0, hf)),
            liquidation_price_by_asset=liq_prices,
            collaterals_usd=collaterals_usd,
            debts_usd=debts_usd,
            asset_lt=asset_lt,
            close_factor=1.0,  # Morpho Blue allows up to 100% debt repayment per liquidation
            liquidation_bonus=liq_bonus,
        )

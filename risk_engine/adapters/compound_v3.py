"""Compound v3 (Comet) protocol adapter."""

from decimal import Decimal
from typing import Any

from risk_engine.adapters.base import (
    INF_HF,
    Position,
    ProtocolAdapter,
    compute_liquidation_prices,
)


class CompoundV3Adapter(ProtocolAdapter):
    """Converts Compound v3 Comet state (collateral factors & absorb) to Position."""

    protocol_id = "compound_v3"

    def to_position(
        self,
        raw_state: dict[str, Any],
        prices: dict[str, float],
    ) -> Position:
        chain_id = int(raw_state["chain_id"])
        market_id = str(raw_state.get("market_id", "compound_v3_usdc"))
        wallet = str(raw_state["wallet_address"])

        base_symbol = str(raw_state.get("base_symbol", "USDC"))
        base_decimals = int(raw_state.get("base_decimals", 6))
        base_borrow_raw = Decimal(str(raw_state.get("borrow_balance", "0")))
        base_price = Decimal(str(prices.get(base_symbol, 1.0)))
        debt_dec = (base_borrow_raw / (Decimal(10) ** base_decimals)) * base_price

        collaterals_usd: dict[str, float] = {}
        asset_lt: dict[str, float] = {}
        total_col = Decimal("0")
        weighted_col = Decimal("0")
        max_bonus = 0.08

        for col in raw_state.get("collaterals", []):
            sym = str(col["symbol"])
            decimals = int(col.get("decimals", 18))
            bal_raw = Decimal(str(col.get("balance", "0")))
            price = Decimal(str(prices.get(sym, col.get("price_usd", 0.0))))
            col_usd = (bal_raw / (Decimal(10) ** decimals)) * price

            # Compound v3 uses liquidateCollateralFactor as LT
            lt = Decimal(str(col.get("liquidate_collateral_factor", "0.85")))
            # liquidationFactor (e.g. 0.93) => bonus = 1 - 0.93 = 0.07
            liq_factor = float(col.get("liquidation_factor", 0.93))
            bonus = max(0.0, 1.0 - liq_factor)

            if col_usd > 0:
                collaterals_usd[sym] = float(col_usd)
                asset_lt[sym] = float(lt)
                total_col += col_usd
                weighted_col += col_usd * lt
                max_bonus = max(max_bonus, bonus)

        col_f = float(total_col)
        debt_f = float(debt_dec)
        debts_usd = {base_symbol: debt_f} if debt_f > 0 else {}
        weighted_lt = float(weighted_col / total_col) if total_col > 0 else 0.0
        hf = float(weighted_col / debt_dec) if debt_dec > 0 else INF_HF

        liq_prices = compute_liquidation_prices(collaterals_usd, asset_lt, debt_f, prices)

        return Position(
            chain_id=chain_id,
            protocol_id=self.protocol_id,
            market_id=market_id,
            wallet_address=wallet,
            collateral_usd=col_f,
            debt_usd=debt_f,
            weighted_lt=min(1.0, max(0.0, weighted_lt)),
            health_factor=min(INF_HF, max(0.0, hf)),
            liquidation_price_by_asset=liq_prices,
            collaterals_usd=collaterals_usd,
            debts_usd=debts_usd,
            asset_lt=asset_lt,
            close_factor=1.0,  # Compound v3 absorb liquidates full underwater account
            liquidation_bonus=max_bonus,
        )

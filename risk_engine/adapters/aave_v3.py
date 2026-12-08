"""Aave v3 protocol adapter (scaled balances & eMode)."""

from decimal import Decimal
from typing import Any

from risk_engine.adapters.base import (
    INF_HF,
    RAY,
    Position,
    ProtocolAdapter,
    compute_liquidation_prices,
)


class AaveV3Adapter(ProtocolAdapter):
    """Converts Aave v3 user reserve data (with scaled balances & eMode) to Position."""

    protocol_id = "aave_v3"

    def to_position(
        self,
        raw_state: dict[str, Any],
        prices: dict[str, float],
    ) -> Position:
        chain_id = int(raw_state["chain_id"])
        market_id = str(raw_state.get("market_id", "aave_v3_core"))
        wallet = str(raw_state["wallet_address"])
        emode_cat = int(raw_state.get("emode_category_id", 0))
        emode_lt = Decimal(str(raw_state.get("emode_lt", "0")))
        emode_bonus = float(raw_state.get("emode_liquidation_bonus", 0.01))

        collaterals_usd: dict[str, float] = {}
        debts_usd: dict[str, float] = {}
        asset_lt: dict[str, float] = {}
        total_collateral = Decimal("0")
        total_debt = Decimal("0")
        weighted_collateral = Decimal("0")
        max_bonus = 0.05

        for res in raw_state.get("reserves", []):
            sym = str(res["symbol"])
            decimals = int(res.get("decimals", 18))
            scale = Decimal(10) ** decimals
            price = Decimal(str(prices.get(sym, res.get("price_usd", 0.0))))

            scaled_atoken = Decimal(str(res.get("scaled_atoken_balance", "0")))
            liq_index = Decimal(str(res.get("liquidity_index", str(RAY))))
            # Aave v3: actualBalance = scaledBalance * liquidityIndex / RAY
            actual_col_tokens = (scaled_atoken * liq_index) / (RAY * scale)
            col_usd = actual_col_tokens * price

            scaled_debt = Decimal(str(res.get("scaled_variable_debt", "0")))
            borrow_index = Decimal(str(res.get("variable_borrow_index", str(RAY))))
            actual_debt_tokens = (scaled_debt * borrow_index) / (RAY * scale)
            debt_usd = actual_debt_tokens * price

            # eMode overrides LT when user eMode > 0 and reserve belongs to same category
            res_emode = int(res.get("emode_category_id", 0))
            if emode_cat > 0 and res_emode == emode_cat and emode_lt > 0:
                lt = emode_lt
                bonus = emode_bonus
            else:
                lt = Decimal(str(res.get("liquidation_threshold", "0.80")))
                bonus = float(res.get("liquidation_bonus", 0.05))

            if col_usd > 0:
                collaterals_usd[sym] = float(col_usd)
                asset_lt[sym] = float(lt)
                total_collateral += col_usd
                weighted_collateral += col_usd * lt
                max_bonus = max(max_bonus, bonus)

            if debt_usd > 0:
                debts_usd[sym] = float(debt_usd)
                total_debt += debt_usd

        col_f = float(total_collateral)
        debt_f = float(total_debt)
        weighted_lt = float(weighted_collateral / total_collateral) if total_collateral > 0 else 0.0
        hf = float(weighted_collateral / total_debt) if total_debt > 0 else INF_HF
        # Aave v3 close factor is 0.5 when HF >= 0.95, 1.0 when HF < 0.95
        close_factor = 1.0 if hf < 0.95 else 0.5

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
            close_factor=close_factor,
            liquidation_bonus=max_bonus,
        )

"""MakerDAO / Sky protocol adapter (Vaults & Clipper Dutch auctions)."""

from decimal import Decimal
from typing import Any

from risk_engine.adapters.base import (
    INF_HF,
    RAY,
    WAD,
    Position,
    ProtocolAdapter,
    compute_liquidation_prices,
)


class MakerAdapter(ProtocolAdapter):
    """Converts MakerDAO/Sky CDP vault state (ilk, ink, art, mat, chop) to Position."""

    protocol_id = "maker"

    def to_position(
        self,
        raw_state: dict[str, Any],
        prices: dict[str, float],
    ) -> Position:
        chain_id = int(raw_state["chain_id"])
        market_id = str(raw_state.get("market_id", raw_state.get("ilk", "ETH-A")))
        wallet = str(raw_state["wallet_address"])
        col_sym = str(raw_state.get("collateral_symbol", "ETH"))

        # ink in WAD (1e18), art in WAD (1e18), rate in RAY (1e27), mat in RAY (e.g. 1.45e27)
        ink = Decimal(str(raw_state.get("ink", "0"))) / WAD
        art = Decimal(str(raw_state.get("art", "0"))) / WAD
        rate = Decimal(str(raw_state.get("rate", str(RAY)))) / RAY
        mat = Decimal(str(raw_state.get("liquidation_ratio", "1.45")))
        if mat > Decimal("100"):  # handle RAY-scaled mat if passed
            mat = mat / RAY

        # Clipper auction penalty (chop, e.g. 1.13 => 13% penalty)
        chop = float(raw_state.get("chop", 1.13))
        if chop > 10:
            chop = chop / float(WAD)
        liquidation_bonus = max(0.0, chop - 1.0)

        price = Decimal(str(prices.get(col_sym, raw_state.get("price_usd", 0.0))))
        col_usd = ink * price
        debt_usd = art * rate  # DAI/USDS pegged at $1

        lt = Decimal("1") / mat if mat > 0 else Decimal("0")
        col_f = float(col_usd)
        debt_f = float(debt_usd)
        lt_f = min(1.0, max(0.0, float(lt)))

        collaterals_usd = {col_sym: col_f} if col_f > 0 else {}
        debts_usd = {"DAI": debt_f} if debt_f > 0 else {}
        asset_lt = {col_sym: lt_f} if col_f > 0 else {}

        hf = float((col_usd * lt) / debt_usd) if debt_usd > 0 else INF_HF
        liq_prices = compute_liquidation_prices(collaterals_usd, asset_lt, debt_f, prices)

        return Position(
            chain_id=chain_id,
            protocol_id=self.protocol_id,
            market_id=market_id,
            wallet_address=wallet,
            collateral_usd=col_f,
            debt_usd=debt_f,
            weighted_lt=lt_f,
            health_factor=min(INF_HF, max(0.0, hf)),
            liquidation_price_by_asset=liq_prices,
            collaterals_usd=collaterals_usd,
            debts_usd=debts_usd,
            asset_lt=asset_lt,
            close_factor=1.0,  # Clipper auctions full vault debt when triggered
            liquidation_bonus=min(0.5, liquidation_bonus),
        )

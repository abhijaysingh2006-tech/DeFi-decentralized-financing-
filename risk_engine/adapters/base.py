"""Canonical Position model and ProtocolAdapter base interface."""

from abc import ABC, abstractmethod
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field

RAY = Decimal("1e27")
WAD = Decimal("1e18")
INF_HF = 999.0


class Position(BaseModel):
    """Canonical lending position across all supported DeFi protocols."""

    chain_id: int
    protocol_id: str
    market_id: str
    wallet_address: str

    collateral_usd: float = Field(ge=0.0)
    debt_usd: float = Field(ge=0.0)
    weighted_lt: float = Field(ge=0.0, le=1.0)
    health_factor: float = Field(ge=0.0)
    liquidation_price_by_asset: dict[str, float] = Field(default_factory=dict)

    # Asset-level USD breakdown for cascade & concentration modeling
    collaterals_usd: dict[str, float] = Field(default_factory=dict)
    debts_usd: dict[str, float] = Field(default_factory=dict)
    asset_lt: dict[str, float] = Field(default_factory=dict)
    close_factor: float = Field(default=0.5, ge=0.0, le=1.0)
    liquidation_bonus: float = Field(default=0.05, ge=0.0, le=1.0)


def compute_liquidation_prices(
    collaterals_usd: dict[str, float],
    asset_lt: dict[str, float],
    debt_usd: float,
    prices: dict[str, float],
) -> dict[str, float]:
    """Compute the asset price at which HF = 1.0, holding all other assets constant.

    Formula for asset k:
        (sum_{j != k} C_j * LT_j + Q_k * P_liq_k * LT_k) / debt_usd = 1.0
        => P_liq_k = (debt_usd - sum_{j != k} C_j * LT_j) / (Q_k * LT_k)
    """
    if debt_usd <= 0.0:
        return {}
    total_weighted = sum(
        usd * asset_lt.get(sym, 0.0) for sym, usd in collaterals_usd.items()
    )
    liq_prices: dict[str, float] = {}
    for sym, usd in collaterals_usd.items():
        lt = asset_lt.get(sym, 0.0)
        price = prices.get(sym, 0.0)
        if usd <= 0.0 or lt <= 0.0 or price <= 0.0:
            continue
        qty = usd / price
        other_weighted = total_weighted - (usd * lt)
        needed_weighted = debt_usd - other_weighted
        if needed_weighted <= 0.0:
            liq_prices[sym] = 0.0
        else:
            liq_prices[sym] = max(0.0, needed_weighted / (qty * lt))
    return liq_prices


class ProtocolAdapter(ABC):
    """Abstract base class converting raw protocol state into a canonical Position."""

    protocol_id: str

    @abstractmethod
    def to_position(
        self,
        raw_state: dict[str, Any],
        prices: dict[str, float],
    ) -> Position:
        """Convert raw on-chain/synthetic state + asset prices into canonical Position."""

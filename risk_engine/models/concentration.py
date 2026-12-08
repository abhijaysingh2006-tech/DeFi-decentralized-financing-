"""Concentration, HHI, and Collateral Correlation / Contagion model."""

from collections.abc import Sequence

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from risk_engine.adapters.base import Position


class ConcentrationResult(BaseModel):
    top1_share: float = Field(ge=0.0, le=1.0)
    top5_share: float = Field(ge=0.0, le=1.0)
    top10_share: float = Field(ge=0.0, le=1.0)
    hhi: float = Field(ge=0.0, le=1.0)
    contagion_exposure_usd: float = Field(ge=0.0)
    correlation_matrix: dict[str, dict[str, float]] = Field(default_factory=dict)


def compute_concentration_metrics(
    positions: Sequence[Position],
    returns_df: pd.DataFrame | None = None,
    correlation_threshold: float = 0.70,
) -> ConcentrationResult:
    """Compute borrower concentration (Top-1/5/10, HHI) and correlated contagion exposure."""
    debts = np.array([p.debt_usd for p in positions if p.debt_usd > 0], dtype=np.float64)
    total_debt = float(np.sum(debts))

    if total_debt <= 0.0 or len(debts) == 0:
        return ConcentrationResult(
            top1_share=0.0,
            top5_share=0.0,
            top10_share=0.0,
            hhi=0.0,
            contagion_exposure_usd=0.0,
            correlation_matrix={},
        )

    sorted_debts = np.sort(debts)[::-1]
    shares = sorted_debts / total_debt

    top1 = float(shares[0])
    top5 = float(np.sum(shares[:5]))
    top10 = float(np.sum(shares[:10]))
    hhi = float(np.sum(shares**2))

    corr_dict: dict[str, dict[str, float]] = {}
    high_corr_assets: set[str] = set()

    if returns_df is not None and not returns_df.empty and returns_df.shape[1] >= 2:
        corr = returns_df.corr().fillna(0.0)
        corr_np = corr.to_numpy(dtype=np.float64)
        cols = [str(c) for c in corr.columns]
        for i, a in enumerate(cols):
            corr_dict[a] = {b: round(float(corr_np[j, i]), 4) for j, b in enumerate(cols)}
            for j, b in enumerate(cols):
                if i != j and float(corr_np[i, j]) >= correlation_threshold:
                    high_corr_assets.add(a)
                    high_corr_assets.add(b)

    contagion_usd = 0.0
    if high_corr_assets:
        for p in positions:
            if p.debt_usd > 0 and any(sym in high_corr_assets for sym in p.collaterals_usd):
                contagion_usd += p.debt_usd

    return ConcentrationResult(
        top1_share=round(top1, 6),
        top5_share=round(top5, 6),
        top10_share=round(top10, 6),
        hhi=round(hhi, 6),
        contagion_exposure_usd=round(contagion_usd, 2),
        correlation_matrix=corr_dict,
    )

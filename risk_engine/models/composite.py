"""Composite Risk Score (0-100, higher = riskier) with full explainability."""

from pydantic import BaseModel, Field


class ScoreWeights(BaseModel):
    oracle: float = 25.0
    liquidity: float = 20.0
    concentration: float = 15.0
    cascade: float = 25.0
    near_liquidation: float = 15.0


class ScoreComponent(BaseModel):
    name: str
    label: str
    raw_score: float = Field(ge=0.0, le=100.0)
    weight_pct: float
    contribution: float
    explanation: str


class CompositeScoreResult(BaseModel):
    total_score: float = Field(ge=0.0, le=100.0)
    status: str
    components: list[ScoreComponent]
    headline: str


def compute_composite_score(
    oracle_score: float,
    liquidity_utilization_pct: float,
    hhi: float,
    cascade_liquidated_pct: float,
    near_liquidation_debt_pct: float,
    weights: ScoreWeights | None = None,
) -> CompositeScoreResult:
    """Compute weighted composite risk score (0-100) and explainable component breakdown."""
    w = weights or ScoreWeights()
    total_w = w.oracle + w.liquidity + w.concentration + w.cascade + w.near_liquidation
    if total_w <= 0:
        raise ValueError("Score weights must sum to a positive value")

    # Normalize each input metric to [0, 100]
    norm_oracle = min(100.0, max(0.0, oracle_score))
    # Utilization above 80% ramps sharply
    norm_liq = min(100.0, max(0.0, liquidity_utilization_pct))
    # HHI of 0.25+ is highly concentrated (100)
    norm_conc = min(100.0, max(0.0, (hhi / 0.25) * 100.0))
    # Cascade: 25% of debt liquidated in -20% shock = 100
    norm_cascade = min(100.0, max(0.0, (cascade_liquidated_pct / 25.0) * 100.0))
    # Near liquidation: 15% of debt with HF < 1.2 = 100
    norm_near_liq = min(100.0, max(0.0, (near_liquidation_debt_pct / 15.0) * 100.0))

    raws = [
        (
            "oracle",
            "Oracle Health",
            norm_oracle,
            w.oracle,
            f"Oracle severity is {norm_oracle:.0f}/100 based on feed staleness and DEX spread.",
        ),
        (
            "liquidity",
            "Liquidity Utilization",
            norm_liq,
            w.liquidity,
            f"Market utilization is {liquidity_utilization_pct:.1f}% of supplied liquidity.",
        ),
        (
            "concentration",
            "Whale Concentration",
            norm_conc,
            w.concentration,
            f"Borrower HHI is {hhi:.3f} (normalized {norm_conc:.0f}/100).",
        ),
        (
            "cascade",
            "Cascade Vulnerability",
            norm_cascade,
            w.cascade,
            f"{cascade_liquidated_pct:.1f}% of debt would liquidate in a -20% stress shock.",
        ),
        (
            "near_liquidation",
            "Near-Liquidation Share",
            norm_near_liq,
            w.near_liquidation,
            f"{near_liquidation_debt_pct:.1f}% of debt sits below Health Factor 1.20.",
        ),
    ]

    components: list[ScoreComponent] = []
    total_score = 0.0
    for name, label, raw, weight, expl in raws:
        weight_pct = (weight / total_w) * 100.0
        contrib = raw * (weight / total_w)
        total_score += contrib
        components.append(
            ScoreComponent(
                name=name,
                label=label,
                raw_score=round(raw, 2),
                weight_pct=round(weight_pct, 2),
                contribution=round(contrib, 2),
                explanation=expl,
            )
        )

    total_score = round(min(100.0, max(0.0, total_score)), 2)
    if total_score >= 75.0:
        status = "Critical"
        headline = "High risk: Immediate liquidation or oracle stress detected."
    elif total_score >= 50.0:
        status = "Danger"
        headline = "Elevated risk: Significant debt is vulnerable to market drops."
    elif total_score >= 25.0:
        status = "Watch"
        headline = "Moderate risk: Market is stable with pockets to monitor."
    else:
        status = "Safe"
        headline = "Low risk: Lending markets are well-collateralized and healthy."

    return CompositeScoreResult(
        total_score=total_score,
        status=status,
        components=components,
        headline=headline,
    )

"""Protocol heatmap, summary, trajectories, and position watchlist endpoints."""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import desc, func, select

from api.auth import RequireRead
from api.mode import RequestMode
from api.rate_limit import enforce_rate_limit, get_read_limit
from api.schemas import (
    HeatmapCell,
    HeatmapResponse,
    HeatmapRow,
    PositionListResponse,
    ProtocolSummaryResponse,
    TrajectoriesResponse,
    TrajectoryPoint,
)
from risk_engine.config import get_settings
from risk_engine.db import PositionModel, PositionTrajectoryModel, ProtocolMetricModel

router = APIRouter(prefix="/v1", tags=["protocols"])

PROTOCOL_NAMES = {
    "aave_v3": "Aave v3",
    "compound_v3": "Compound v3",
    "maker": "MakerDAO / Sky",
    "morpho_blue": "Morpho Blue",
}


def _score_to_status(score: float) -> str:
    if score >= 75.0:
        return "Critical"
    if score >= 50.0:
        return "Danger"
    if score >= 25.0:
        return "Watch"
    return "Safe"


@router.get("/protocols/heatmap", response_model=HeatmapResponse)
async def get_protocols_heatmap(
    request: Request,
    mode: RequestMode,
    api_key: str = RequireRead,
) -> HeatmapResponse:
    await enforce_rate_limit(request, api_key, get_read_limit(), "read")
    settings = get_settings()
    now = datetime.now(UTC)
    session_factory = request.app.state.session_factory

    async with session_factory() as session:
        metrics = (
            await session.execute(
                select(ProtocolMetricModel).where(ProtocolMetricModel.data_source == mode)
            )
        ).scalars().all()

    rows: list[HeatmapRow] = []
    latest_ts: datetime | None = None
    for m in metrics:
        if latest_ts is None or m.updated_at > latest_ts:
            latest_ts = m.updated_at
        cells = [
            HeatmapCell(
                metric="oracle",
                label="Oracle",
                score=round(m.oracle_score, 1),
                status=_score_to_status(m.oracle_score),
                tooltip="Measures price feed freshness and DEX spread.",
            ),
            HeatmapCell(
                metric="liquidity",
                label="Liquidity",
                score=round(m.liquidity_score, 1),
                status=_score_to_status(m.liquidity_score),
                tooltip="Share of supplied liquidity currently borrowed.",
            ),
            HeatmapCell(
                metric="concentration",
                label="Concentration",
                score=round(m.concentration_score, 1),
                status=_score_to_status(m.concentration_score),
                tooltip="How heavily debt is concentrated in top whale borrowers.",
            ),
            HeatmapCell(
                metric="cascade",
                label="Cascade",
                score=round(m.cascade_score, 1),
                status=_score_to_status(m.cascade_score),
                tooltip="Estimated debt liquidated in a -20% market shock.",
            ),
            HeatmapCell(
                metric="near_liquidation",
                label="Near-Liq",
                score=round(m.near_liquidation_score, 1),
                status=_score_to_status(m.near_liquidation_score),
                tooltip="Share of debt with Health Factor below 1.20.",
            ),
        ]
        rows.append(
            HeatmapRow(
                chain_id=m.chain_id,
                protocol_id=m.protocol_id,
                protocol_name=PROTOCOL_NAMES.get(m.protocol_id, m.protocol_id),
                market_id=m.market_id,
                composite_score=round(m.composite_score, 1),
                status=_score_to_status(m.composite_score),
                total_collateral_usd=m.total_collateral_usd,
                total_debt_usd=m.total_debt_usd,
                cells=cells,
            )
        )

    overall = round(sum(r.composite_score for r in rows) / len(rows), 1) if rows else 0.0
    overall_status = _score_to_status(overall)
    if overall_status == "Safe":
        headline = "Yes — DeFi lending markets are well-collateralized and operating normally."
    elif overall_status == "Watch":
        headline = "Mostly safe — some pockets of leverage or oracle drift are worth watching."
    elif overall_status == "Danger":
        headline = "Caution — elevated liquidation risk detected across major lending pools."
    else:
        headline = "Alert — critical market stress and imminent liquidations detected."

    freshness = (now - (latest_ts.replace(tzinfo=UTC) if latest_ts.tzinfo is None else latest_ts)).total_seconds() if latest_ts else 0.0
    coverage_note = (
        f"Based on borrowers active in the last {settings.bootstrap_lookback_days} days"
        if mode == "live"
        else "Synthetic demo dataset (all 4 protocols)"
    )
    return HeatmapResponse(
        as_of=now,
        data_freshness_seconds=max(0.0, round(freshness, 2)),
        data_source=mode,
        data_mode=mode,
        overall_score=overall,
        overall_status=overall_status,
        headline=headline,
        coverage_note=coverage_note,
        rows=rows,
    )


@router.get("/protocols/{protocol_id}/summary", response_model=ProtocolSummaryResponse)
async def get_protocol_summary(
    protocol_id: str,
    request: Request,
    mode: RequestMode,
    api_key: str = RequireRead,
) -> ProtocolSummaryResponse:
    await enforce_rate_limit(request, api_key, get_read_limit(), "read")
    now = datetime.now(UTC)
    session_factory = request.app.state.session_factory

    async with session_factory() as session:
        m = (
            await session.execute(
                select(ProtocolMetricModel).where(
                    ProtocolMetricModel.protocol_id == protocol_id,
                    ProtocolMetricModel.data_source == mode,
                )
            )
        ).scalars().first()

    if m is None:
        raise HTTPException(status_code=404, detail=f"Protocol '{protocol_id}' not found")

    m_ts = m.updated_at.replace(tzinfo=UTC) if m.updated_at.tzinfo is None else m.updated_at
    freshness = (now - m_ts).total_seconds()
    return ProtocolSummaryResponse(
        as_of=now,
        data_freshness_seconds=max(0.0, round(freshness, 2)),
        data_source=mode,
        chain_id=m.chain_id,
        protocol_id=m.protocol_id,
        market_id=m.market_id,
        total_collateral_usd=m.total_collateral_usd,
        total_debt_usd=m.total_debt_usd,
        utilization_pct=m.utilization_pct,
        composite_score=m.composite_score,
        status=_score_to_status(m.composite_score),
        score_breakdown=m.score_breakdown,
        hhi=m.hhi,
        top1_share=m.top1_share,
        top5_share=m.top5_share,
        top10_share=m.top10_share,
        contagion_exposure_usd=m.contagion_exposure_usd,
        near_liquidation_count=m.near_liquidation_count,
        position_count=m.position_count,
    )


@router.get("/protocols/{protocol_id}/positions", response_model=PositionListResponse)
async def get_protocol_positions(
    protocol_id: str,
    request: Request,
    mode: RequestMode,
    tier: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    sort_by: str = Query(default="health_factor"),
    api_key: str = RequireRead,
) -> PositionListResponse:
    await enforce_rate_limit(request, api_key, get_read_limit(), "read")
    now = datetime.now(UTC)
    session_factory = request.app.state.session_factory

    async with session_factory() as session:
        base_q = select(PositionModel).where(
            PositionModel.protocol_id == protocol_id,
            PositionModel.data_source == mode,
        )
        count_q = (
            select(func.count())
            .select_from(PositionModel)
            .where(PositionModel.protocol_id == protocol_id, PositionModel.data_source == mode)
        )
        if tier:
            base_q = base_q.where(PositionModel.risk_tier == tier)
            count_q = count_q.where(PositionModel.risk_tier == tier)

        order_col = PositionModel.debt_usd.desc() if sort_by == "debt_usd" else PositionModel.health_factor.asc()
        rows = (await session.execute(base_q.order_by(order_col).offset(offset).limit(limit))).scalars().all()
        total = (await session.execute(count_q)).scalar_one()

    items = [
        {
            "chain_id": r.chain_id,
            "protocol_id": r.protocol_id,
            "market_id": r.market_id,
            "wallet_address": r.wallet_address,
            "collateral_usd": r.collateral_usd,
            "debt_usd": r.debt_usd,
            "health_factor": r.health_factor,
            "hf_slope_per_hour": r.hf_slope_per_hour,
            "estimated_ttl_hours": r.estimated_ttl_hours,
            "risk_tier": r.risk_tier,
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    ]
    freshness = max((now - (r.updated_at.replace(tzinfo=UTC) if r.updated_at.tzinfo is None else r.updated_at)).total_seconds() for r in rows) if rows else 0.0
    return PositionListResponse(
        as_of=now,
        data_freshness_seconds=max(0.0, round(freshness, 2)),
        total=total,
        items=items,
    )


@router.get("/markets/{market_id}/trajectories", response_model=TrajectoriesResponse)
async def get_market_trajectories(
    market_id: str,
    request: Request,
    mode: RequestMode,
    limit: int = Query(default=100, ge=1, le=500),
    api_key: str = RequireRead,
) -> TrajectoriesResponse:
    await enforce_rate_limit(request, api_key, get_read_limit(), "read")
    now = datetime.now(UTC)
    session_factory = request.app.state.session_factory

    if mode == "live":
        return TrajectoriesResponse(as_of=now, data_freshness_seconds=0.0, data_source=mode, market_id=market_id, points=[])

    async with session_factory() as session:
        rows = (
            await session.execute(
                select(
                    PositionTrajectoryModel.ts,
                    func.avg(PositionTrajectoryModel.health_factor).label("avg_hf"),
                    func.min(PositionTrajectoryModel.health_factor).label("min_hf"),
                    func.sum(PositionTrajectoryModel.collateral_usd).label("sum_col"),
                    func.sum(PositionTrajectoryModel.debt_usd).label("sum_debt"),
                )
                .where(PositionTrajectoryModel.market_id == market_id)
                .group_by(PositionTrajectoryModel.ts)
                .order_by(desc(PositionTrajectoryModel.ts))
                .limit(limit)
            )
        ).all()

    points = [
        TrajectoryPoint(
            ts=r.ts,
            avg_hf=round(float(r.avg_hf), 4),
            min_hf=round(float(r.min_hf), 4),
            sum_collateral_usd=round(float(r.sum_col), 2),
            sum_debt_usd=round(float(r.sum_debt), 2),
        )
        for r in reversed(rows)
    ]
    return TrajectoriesResponse(as_of=now, data_freshness_seconds=0.0, market_id=market_id, points=points)

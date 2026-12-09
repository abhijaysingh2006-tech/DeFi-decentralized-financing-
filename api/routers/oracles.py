"""Oracle deviations and feed health endpoint."""

from datetime import UTC, datetime

from fastapi import APIRouter, Request
from sqlalchemy import select

from api.auth import RequireRead
from api.mode import RequestMode
from api.rate_limit import enforce_rate_limit, get_read_limit
from api.schemas import OracleDeviationsResponse
from risk_engine.db import OracleFeedModel

router = APIRouter(prefix="/v1", tags=["oracles"])


@router.get("/oracles/deviations", response_model=OracleDeviationsResponse)
async def get_oracle_deviations(
    request: Request,
    mode: RequestMode,
    api_key: str = RequireRead,
) -> OracleDeviationsResponse:
    await enforce_rate_limit(request, api_key, get_read_limit(), "read")
    now = datetime.now(UTC)
    session_factory = request.app.state.session_factory

    async with session_factory() as session:
        rows = (
            await session.execute(
                select(OracleFeedModel).where(OracleFeedModel.data_source == mode)
            )
        ).scalars().all()

    feeds = [
        {
            "chain_id": r.chain_id,
            "feed_id": r.feed_id,
            "symbol": r.symbol,
            "heartbeat_seconds": r.heartbeat_seconds,
            "deviation_threshold": r.deviation_threshold,
            "spot_price": r.spot_price,
            "twap_price": r.twap_price,
            "dex_price": r.dex_price,
            "dex_depth_usd": r.dex_depth_usd,
            "staleness_seconds": r.staleness_seconds,
            "deviation_pct": r.deviation_pct,
            "l2_sequencer_up": r.l2_sequencer_up,
            "severity": r.severity,
            "manipulation_suspected": r.manipulation_suspected,
            "persisted_spread_ticks": r.persisted_spread_ticks,
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    ]
    freshness = max((now - (r.updated_at.replace(tzinfo=UTC) if r.updated_at.tzinfo is None else r.updated_at)).total_seconds() for r in rows) if rows else 0.0
    return OracleDeviationsResponse(
        as_of=now,
        data_freshness_seconds=max(0.0, round(freshness, 2)),
        data_source=mode,
        feeds=feeds,
    )

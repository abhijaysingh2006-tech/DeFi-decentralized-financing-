"""Liquidation Cascade Simulation endpoints (async job + Redis cache)."""

import asyncio
import hashlib
import json
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from api.auth import RequireRead, RequireSimulate
from api.mode import DataMode, RequestMode
from api.rate_limit import enforce_rate_limit, get_read_limit, get_simulate_limit
from api.schemas import CascadeJobResponse, CascadeSimulationRequest
from risk_engine.adapters.base import Position
from risk_engine.db import OracleFeedModel, PositionModel, SimulationJobModel
from risk_engine.models.cascade import CASCADE_PRESETS, DexPoolConfig, run_cascade_simulation

router = APIRouter(prefix="/v1", tags=["simulations"])


async def _execute_cascade_job(
    job_id: str,
    req: CascadeSimulationRequest,
    cache_key: str,
    mode: DataMode,
    app_state: object,
) -> None:
    session_factory = app_state.session_factory  # type: ignore[attr-defined]
    redis_client = getattr(app_state, "redis", None)
    now = datetime.now(UTC)

    try:
        async with session_factory() as session:
            q = select(PositionModel).where(PositionModel.data_source == mode)
            if req.protocol_id:
                q = q.where(PositionModel.protocol_id == req.protocol_id)
            pos_rows = (await session.execute(q)).scalars().all()
            oracle_rows = (
                await session.execute(select(OracleFeedModel).where(OracleFeedModel.data_source == mode))
            ).scalars().all()

        positions = [
            Position(
                chain_id=r.chain_id,
                protocol_id=r.protocol_id,
                market_id=r.market_id,
                wallet_address=r.wallet_address,
                collateral_usd=r.collateral_usd,
                debt_usd=r.debt_usd,
                weighted_lt=r.weighted_lt,
                health_factor=r.health_factor,
                collaterals_usd=r.collaterals or {},
                debts_usd=r.debts or {},
                asset_lt={k: r.weighted_lt for k in (r.collaterals or {})},
            )
            for r in pos_rows
        ]
        base_prices = {o.symbol: o.spot_price for o in oracle_rows} or {
            "ETH": 2500.0,
            "wstETH": 2950.0,
            "WBTC": 65000.0,
            "CRV": 0.45,
            "USDC": 1.0,
            "DAI": 1.0,
        }
        pools = {
            o.symbol: DexPoolConfig(
                symbol=o.symbol,
                depth_usd=max(1_000_000.0, o.dex_depth_usd * req.dex_depth_multiplier),
            )
            for o in oracle_rows
        }
        shocks = CASCADE_PRESETS.get(req.preset, req.shocks_pct) if req.preset else req.shocks_pct
        result = await asyncio.to_thread(run_cascade_simulation, positions, base_prices, shocks, pools)
        res_dict = result.model_dump()

        async with session_factory() as session:
            job = (await session.execute(select(SimulationJobModel).where(SimulationJobModel.id == job_id))).scalars().first()
            if job:
                job.status = "completed"
                job.result = res_dict
                job.completed_at = datetime.now(UTC)
                await session.commit()

        if redis_client is not None:
            await redis_client.set(cache_key, json.dumps(res_dict), ex=180)
    except Exception as exc:
        async with session_factory() as session:
            job = (await session.execute(select(SimulationJobModel).where(SimulationJobModel.id == job_id))).scalars().first()
            if job:
                job.status = "failed"
                job.result = {"error": str(exc)}
                job.completed_at = now
                await session.commit()


@router.post("/simulations/cascade", response_model=CascadeJobResponse)
async def start_cascade_simulation(
    req: CascadeSimulationRequest,
    request: Request,
    mode: RequestMode,
    api_key: str = RequireSimulate,
) -> CascadeJobResponse:
    await enforce_rate_limit(request, api_key, get_simulate_limit(), "simulate")
    now = datetime.now(UTC)
    shocks = CASCADE_PRESETS.get(req.preset, req.shocks_pct) if req.preset else req.shocks_pct
    raw_key = json.dumps(
        {
            "mode": mode,
            "shocks": shocks,
            "protocol": req.protocol_id,
            "depth": req.dex_depth_multiplier,
        },
        sort_keys=True,
    )
    cache_key = f"cascade:sim:{mode}:" + hashlib.sha256(raw_key.encode()).hexdigest()[:16]

    redis_client = getattr(request.app.state, "redis", None)
    if redis_client is not None:
        cached = await redis_client.get(cache_key)
        if cached:
            return CascadeJobResponse(
                as_of=now,
                data_freshness_seconds=0.0,
                data_source=mode,
                job_id=f"cached-{cache_key[-8:]}",
                status="completed",
                result=json.loads(cached),
            )

    job_id = str(uuid.uuid4())
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        session.add(
            SimulationJobModel(
                id=job_id,
                status="running",
                data_source=mode,
                params=req.model_dump(),
                created_at=now,
            )
        )
        await session.commit()

    asyncio.create_task(_execute_cascade_job(job_id, req, cache_key, mode, request.app.state))
    return CascadeJobResponse(
        as_of=now,
        data_freshness_seconds=0.0,
        data_source=mode,
        job_id=job_id,
        status="running",
        result=None,
    )


@router.get("/simulations/cascade/{job_id}", response_model=CascadeJobResponse)
async def get_cascade_job(
    job_id: str,
    request: Request,
    mode: RequestMode,
    api_key: str = RequireRead,
) -> CascadeJobResponse:
    await enforce_rate_limit(request, api_key, get_read_limit(), "read")
    now = datetime.now(UTC)
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        job = (
            await session.execute(
                select(SimulationJobModel).where(
                    SimulationJobModel.id == job_id,
                    SimulationJobModel.data_source == mode,
                )
            )
        ).scalars().first()
    if job is None:
        raise HTTPException(status_code=404, detail="Simulation job not found")
    return CascadeJobResponse(
        as_of=now,
        data_freshness_seconds=0.0,
        data_source=mode,
        job_id=job.id,
        status=job.status,  # type: ignore[arg-type]
        result=job.result,
    )

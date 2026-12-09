"""Position & wallet inspector endpoints."""

import contextlib
import json
import re
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import desc, func, select

from api.auth import RequireRead
from api.mode import RequestMode
from api.rate_limit import enforce_rate_limit, get_read_limit
from api.schemas import FreshnessResponse, PositionDetailResponse
from risk_engine.db import PositionModel, PositionTrajectoryModel
from risk_engine.models.health_factor import classify_risk_tier

router = APIRouter(prefix="/v1", tags=["positions"])
_ETH_ADDR_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
_ENS_RE = re.compile(r"^[a-zA-Z0-9-]+\.eth$")


class WalletSummaryResponse(FreshnessResponse):
    address: str
    overall_status: str
    min_health_factor: float | None
    total_collateral_usd: float
    total_debt_usd: float
    eth_15_drop_at_risk: bool
    eth_15_drop_message: str
    plain_english: str
    positions: list[dict[str, Any]]


def _validate_wallet_input(address: str, data_mode: str) -> str:
    addr = address.strip()
    if _ETH_ADDR_RE.match(addr):
        return addr.lower()
    if data_mode == "live" and _ENS_RE.match(addr):
        return addr.lower()
    raise HTTPException(
        status_code=422,
        detail="Invalid wallet address. Provide a 42-character 0x Ethereum address"
        + (" or .eth ENS name." if data_mode == "live" else "."),
    )


@router.get("/wallets/{address}/summary", response_model=WalletSummaryResponse)
async def get_wallet_summary(
    address: str,
    request: Request,
    mode: RequestMode,
    api_key: str = RequireRead,
) -> WalletSummaryResponse:
    """Aggregate public lending positions across all protocols/chains for a wallet."""
    await enforce_rate_limit(request, api_key, get_read_limit(), "read")
    norm_addr = _validate_wallet_input(address, mode)
    now = datetime.now(UTC)

    redis_client = getattr(request.app.state, "redis", None)
    cache_key = f"wallet:summary:{mode}:{norm_addr}"
    if redis_client is not None:
        try:
            cached = await redis_client.get(cache_key)
            if cached:
                return WalletSummaryResponse(**json.loads(cached))
        except Exception:
            pass

    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        rows = (
            await session.execute(
                select(PositionModel).where(
                    func.lower(PositionModel.wallet_address) == norm_addr,
                    PositionModel.data_source == mode,
                )
            )
        ).scalars().all()

    if not rows:
        resp = WalletSummaryResponse(
            as_of=now,
            data_freshness_seconds=0.0,
            address=norm_addr,
            overall_status="Safe",
            min_health_factor=None,
            total_collateral_usd=0.0,
            total_debt_usd=0.0,
            eth_15_drop_at_risk=False,
            eth_15_drop_message="No active loans found for this wallet, so a 15% ETH drop would not put you at risk.",
            plain_english="No active borrowing positions were found for this address across Aave v3, Compound v3, MakerDAO, or Morpho Blue.",
            positions=[],
        )
        return resp

    total_col = sum(r.collateral_usd for r in rows)
    total_debt = sum(r.debt_usd for r in rows)
    active_hfs = [r.health_factor for r in rows if r.debt_usd > 0]
    min_hf = min(active_hfs) if active_hfs else 999.0
    overall_status = classify_risk_tier(min_hf)

    # Simulate a 15% ETH/wstETH drop across all positions
    at_risk_after_15 = False
    pos_list: list[dict[str, Any]] = []
    latest_ts: datetime | None = None
    for r in rows:
        r_ts = r.updated_at.replace(tzinfo=UTC) if r.updated_at.tzinfo is None else r.updated_at
        if latest_ts is None or r_ts > latest_ts:
            latest_ts = r_ts
        cols = r.collaterals or {}
        shocked_col = sum(
            usd * (0.85 if sym in ("ETH", "wstETH", "WETH") else 1.0)
            for sym, usd in cols.items()
        )
        if not cols:
            shocked_col = r.collateral_usd * 0.85
        shocked_hf = (shocked_col * r.weighted_lt) / r.debt_usd if r.debt_usd > 0 else 999.0
        if shocked_hf < 1.05 and r.debt_usd > 0:
            at_risk_after_15 = True

        pos_list.append(
            {
                "chain_id": r.chain_id,
                "protocol_id": r.protocol_id,
                "market_id": r.market_id,
                "collateral_usd": r.collateral_usd,
                "debt_usd": r.debt_usd,
                "health_factor": r.health_factor,
                "risk_tier": r.risk_tier,
                "shocked_15_hf": round(shocked_hf, 3),
            }
        )

    eth_msg = (
        "A 15% ETH drop would put you at risk (pushing at least one loan below 1.05 Health Factor)."
        if at_risk_after_15
        else "A 15% ETH drop would not put you at risk — your collateral buffer remains above 1.05."
    )
    plain = (
        f"Found {len(rows)} position(s) with ${total_col:,.0f} collateral and ${total_debt:,.0f} debt. "
        f"Lowest Health Factor is {min_hf:.2f} ({overall_status})."
    )
    freshness = max(0.0, (now - latest_ts).total_seconds()) if latest_ts else 0.0

    resp = WalletSummaryResponse(
        as_of=now,
        data_freshness_seconds=round(freshness, 2),
        data_source=mode,
        address=norm_addr,
        overall_status=overall_status,
        min_health_factor=round(min_hf, 3),
        total_collateral_usd=round(total_col, 2),
        total_debt_usd=round(total_debt, 2),
        eth_15_drop_at_risk=at_risk_after_15,
        eth_15_drop_message=eth_msg,
        plain_english=plain,
        positions=pos_list,
    )
    if redis_client is not None:
        with contextlib.suppress(Exception):
            await redis_client.set(cache_key, resp.model_dump_json(), ex=15)
    return resp


@router.get("/positions/{chain}/{protocol}/{wallet}", response_model=PositionDetailResponse)
async def get_position_detail(
    chain: int,
    protocol: str,
    wallet: str,
    request: Request,
    mode: RequestMode,
    api_key: str = RequireRead,
) -> PositionDetailResponse:
    await enforce_rate_limit(request, api_key, get_read_limit(), "read")
    now = datetime.now(UTC)
    session_factory = request.app.state.session_factory

    async with session_factory() as session:
        pos = (
            await session.execute(
                select(PositionModel).where(
                    PositionModel.chain_id == chain,
                    PositionModel.protocol_id == protocol,
                    PositionModel.wallet_address == wallet,
                    PositionModel.data_source == mode,
                )
            )
        ).scalars().first()

        if pos is None:
            raise HTTPException(status_code=404, detail="Position not found")

        traj_rows = (
            await session.execute(
                select(PositionTrajectoryModel)
                .where(
                    PositionTrajectoryModel.chain_id == chain,
                    PositionTrajectoryModel.protocol_id == protocol,
                    PositionTrajectoryModel.wallet_address == wallet,
                )
                .order_by(desc(PositionTrajectoryModel.ts))
                .limit(100)
            )
        ).scalars().all()

    pos_ts = pos.updated_at.replace(tzinfo=UTC) if pos.updated_at.tzinfo is None else pos.updated_at
    freshness = max(0.0, (now - pos_ts).total_seconds())
    return PositionDetailResponse(
        as_of=now,
        data_freshness_seconds=round(freshness, 2),
        data_source=mode,
        chain_id=pos.chain_id,
        protocol_id=pos.protocol_id,
        market_id=pos.market_id,
        wallet_address=pos.wallet_address,
        collateral_usd=pos.collateral_usd,
        debt_usd=pos.debt_usd,
        weighted_lt=pos.weighted_lt,
        health_factor=pos.health_factor,
        hf_slope_per_hour=pos.hf_slope_per_hour,
        estimated_ttl_hours=pos.estimated_ttl_hours,
        risk_tier=pos.risk_tier,
        liquidation_prices=pos.liquidation_prices or {},
        collaterals=pos.collaterals or {},
        debts=pos.debts or {},
        trajectory=[
            {
                "ts": t.ts.isoformat(),
                "health_factor": t.health_factor,
                "collateral_usd": t.collateral_usd,
                "debt_usd": t.debt_usd,
            }
            for t in reversed(traj_rows)
        ],
    )

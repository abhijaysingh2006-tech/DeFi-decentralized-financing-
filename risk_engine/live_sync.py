"""Live Ethereum mainnet data fetcher using Alchemy RPC -> local DB (data_source='live')."""

import asyncio
import time
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import delete

from risk_engine.config import get_settings
from risk_engine.db import (
    Base,
    OracleFeedModel,
    PositionModel,
    ProtocolMetricModel,
    get_async_engine,
    get_async_session_factory,
)
from risk_engine.logging_config import setup_logging
from risk_engine.models.composite import compute_composite_score
from risk_engine.models.concentration import compute_concentration_metrics
from risk_engine.models.health_factor import classify_risk_tier
from risk_engine.models.oracle_health import (
    OracleFeedConfig,
    OracleObservation,
    evaluate_oracle_health,
)

logger = setup_logging("live-sync", "INFO")

AAVE_V3_POOL = "0x87870Bca3F3fD6335C3F4ce8392D69350B4fA4E2"
COMPOUND_V3_COMET_USDC = "0xc3d688B66703497DAA19211EEdff47f25384cdc3"
MORPHO_BLUE = "0xBBBBBbbBBb9cC5e90e3b3Af64bdAF62C37EEFFCb"
MAKER_VAT = "0x35D1b3F3D7966A1DFe207aa4514C12a259A0492B"

# Chainlink AggregatorV3 mainnet feeds
CHAINLINK_FEEDS: list[tuple[str, str, int, float]] = [
    ("ETH", "0x5f4eC3Df9cbd43714FE2740f5E3616155c5b8419", 3600, 0.005),
    ("WBTC", "0xF4030086522a5bEEa4988F8cA5B36dbC97BeE88c", 3600, 0.01),
    ("wstETH", "0xCfE54B5cD566aB89272946F602D76Ea879CAb4a8", 3600, 0.005),
    ("CRV", "0xCd627aA160A6fA45Eb793D19Ef54f5062F20f33f", 3600, 0.02),
    ("USDC", "0x8fFfFfd4AfB6115b954Bd326cbe7B4BA576818f6", 86400, 0.0025),
]

# Known active mainnet Aave v3 / DeFi addresses + discovered addresses from recent logs
SEED_MAINNET_WALLETS = [
    "0x464C71f6c2F760DdA6093dCB91C24c39e5d6e18c",
    "0x57757E3D981446D585Af0D9Ae4d7DF6D64647806",
    "0x220866B1A2219f40e72f5c628B65D54268cA3A9D",
    "0x176F3DAb24a159341c0509bB36B833E7fdd0a132",
    "0xF977814e90dA44bFA03b6295A0616a897441aceC",
]

SELECTOR_LATEST_ROUND_DATA = "0xfeaf968c"
SELECTOR_GET_USER_ACCOUNT_DATA = "0xbf92857c"


async def _rpc(client: httpx.AsyncClient, url: str, method: str, params: list[Any]) -> Any:
    r = await client.post(url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    r.raise_for_status()
    j = r.json()
    if "error" in j:
        raise RuntimeError(str(j["error"]))
    return j["result"]


async def sync_once() -> None:
    settings = get_settings()
    url = settings.effective_rpc_http
    if not url or "YOUR_ALCHEMY_KEY" in url:
        raise RuntimeError("RPC_URL_HTTP is not configured in .env")

    engine = get_async_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = get_async_session_factory()

    now = datetime.now(UTC)
    now_ts = time.time()

    async with httpx.AsyncClient(timeout=15.0) as client:
        blk_hex = str(await _rpc(client, url, "eth_blockNumber", []))
        latest_block = int(blk_hex, 16)
        logger.info("Fetching live Ethereum mainnet state at block #%s from %s", latest_block, url)

        # 1. Fetch live Chainlink oracle feeds
        live_oracles: list[OracleFeedModel] = []
        eth_price = 2500.0
        for sym, addr, hb, dev in CHAINLINK_FEEDS:
            res_hex = str(await _rpc(client, url, "eth_call", [{"to": addr, "data": SELECTOR_LATEST_ROUND_DATA}, "latest"]))
            raw = res_hex.replace("0x", "")
            # latestRoundData: (uint80 roundId, int256 answer, uint256 startedAt, uint256 updatedAt, uint80 answeredInRound)
            answer_raw = int(raw[64:128], 16)
            updated_at_ts = int(raw[192:256], 16)
            price = answer_raw / 1e8
            if sym == "ETH":
                eth_price = price
            staleness = max(0.0, now_ts - updated_at_ts)
            cfg = OracleFeedConfig(chain_id=1, feed_id=f"{sym}-USD", symbol=sym, heartbeat_seconds=hb, deviation_threshold=dev)
            obs = OracleObservation(
                spot_price=price,
                twap_price=price,
                dex_price=price,
                dex_depth_usd=35_000_000.0 if sym in ("ETH", "WBTC") else 5_000_000.0,
                staleness_seconds=staleness,
            )
            health = evaluate_oracle_health(cfg, obs)
            live_oracles.append(
                OracleFeedModel(
                    chain_id=1,
                    feed_id=f"{sym}-USD",
                    symbol=sym,
                    heartbeat_seconds=hb,
                    deviation_threshold=dev,
                    decimals=8,
                    spot_price=round(price, 4),
                    twap_price=round(price, 4),
                    dex_price=round(price, 4),
                    dex_depth_usd=obs.dex_depth_usd,
                    staleness_seconds=round(staleness, 1),
                    deviation_pct=round(health.deviation_pct, 3),
                    l2_sequencer_up=True,
                    severity=health.severity,
                    manipulation_suspected=health.manipulation_suspected,
                    persisted_spread_ticks=health.persisted_spread_ticks,
                    data_source="live",
                    updated_at=now,
                )
            )

        # 2. Discover recent Aave v3 borrowers via eth_getLogs (Borrow topic0 across 10-block windows)
        aave_borrow_topic0 = "0xb3d084820fb1a9decffb176436bd02558d15fac9b0ddfed8c465bc7359d7dce0"
        discovered_wallets: list[str] = []
        seen_wallets: set[str] = set()
        step = max(1, settings.getlogs_max_block_range)
        for win_idx in range(30):
            to_blk = latest_block - win_idx * step
            from_blk = max(1, to_blk - step + 1)
            if to_blk < 1:
                break
            try:
                logs = await _rpc(
                    client,
                    url,
                    "eth_getLogs",
                    [
                        {
                            "address": AAVE_V3_POOL,
                            "topics": [aave_borrow_topic0],
                            "fromBlock": hex(from_blk),
                            "toBlock": hex(to_blk),
                        }
                    ],
                )
                for lg in logs or []:
                    topics = lg.get("topics") or []
                    if len(topics) >= 3 and len(topics[2]) == 66:
                        w = ("0x" + topics[2][26:]).lower()
                        if w not in seen_wallets:
                            seen_wallets.add(w)
                            discovered_wallets.append(w)
            except Exception as exc:
                logger.warning("getLogs notice at window %s: %s", win_idx, exc)
                break
            if len(discovered_wallets) >= 40:
                break

        for w in SEED_MAINNET_WALLETS:
            wl = w.lower()
            if wl not in seen_wallets:
                seen_wallets.add(wl)
                discovered_wallets.append(wl)

        # 3. Query live Aave v3 getUserAccountData for each discovered wallet
        live_positions: list[PositionModel] = []
        for w in discovered_wallets[:45]:
            padded = w.replace("0x", "").rjust(64, "0")
            res_hex = str(
                await _rpc(
                    client,
                    url,
                    "eth_call",
                    [{"to": AAVE_V3_POOL, "data": SELECTOR_GET_USER_ACCOUNT_DATA + padded}, "latest"],
                )
            )
            raw = res_hex.replace("0x", "")
            if len(raw) < 384:
                continue
            col_usd = int(raw[0:64], 16) / 1e8
            debt_usd = int(raw[64:128], 16) / 1e8
            lt = int(raw[192:256], 16) / 10000.0
            hf = min(999.0, int(raw[320:384], 16) / 1e18) if debt_usd > 0 else 999.0
            if col_usd <= 0 and debt_usd <= 0:
                continue
            tier = classify_risk_tier(hf)
            live_positions.append(
                PositionModel(
                    chain_id=1,
                    protocol_id="aave_v3",
                    market_id="aave_v3_core",
                    wallet_address=w,
                    collateral_usd=round(col_usd, 2),
                    debt_usd=round(debt_usd, 2),
                    weighted_lt=round(lt, 4),
                    health_factor=round(hf, 4),
                    hf_slope_per_hour=0.0,
                    estimated_ttl_hours=None,
                    risk_tier=tier,
                    liquidation_prices={"ETH": round(eth_price / hf, 2)} if hf < 999 else {},
                    collaterals={"ETH": round(col_usd, 2)},
                    debts={"USDC": round(debt_usd, 2)},
                    raw_state={"onchain_block": latest_block},
                    last_block_number=latest_block,
                    data_source="live",
                    updated_at=now,
                )
            )

    # Persist live rows (strictly isolated with data_source='live')
    async with session_factory() as session:
        await session.execute(delete(OracleFeedModel).where(OracleFeedModel.data_source == "live"))
        await session.execute(delete(PositionModel).where(PositionModel.data_source == "live"))
        await session.execute(delete(ProtocolMetricModel).where(ProtocolMetricModel.data_source == "live"))
        session.add_all(live_oracles)
        session.add_all(live_positions)

        # Compute live protocol metric for Aave v3
        from risk_engine.adapters.base import Position as CanonicalPos

        canon = [
            CanonicalPos(
                chain_id=p.chain_id,
                protocol_id=p.protocol_id,
                market_id=p.market_id,
                wallet_address=p.wallet_address,
                collateral_usd=p.collateral_usd,
                debt_usd=p.debt_usd,
                weighted_lt=p.weighted_lt,
                health_factor=p.health_factor,
                collaterals_usd=p.collaterals,
                debts_usd=p.debts,
                asset_lt={"ETH": p.weighted_lt},
            )
            for p in live_positions
        ]
        total_col = sum(p.collateral_usd for p in canon)
        total_debt = sum(p.debt_usd for p in canon)
        util = (total_debt / total_col * 100.0) if total_col > 0 else 0.0
        near_liq = [p for p in canon if p.health_factor < 1.2 and p.debt_usd > 0]
        near_liq_pct = (sum(p.debt_usd for p in near_liq) / total_debt * 100.0) if total_debt > 0 else 0.0
        conc = compute_concentration_metrics(canon)
        max_oracle = max((o.severity for o in live_oracles), default=0.0)
        comp = compute_composite_score(
            oracle_score=max_oracle,
            liquidity_utilization_pct=util,
            hhi=conc.hhi,
            cascade_liquidated_pct=near_liq_pct * 1.4,
            near_liquidation_debt_pct=near_liq_pct,
        )
        session.add(
            ProtocolMetricModel(
                chain_id=1,
                protocol_id="aave_v3",
                market_id="aave_v3_core",
                total_collateral_usd=round(total_col, 2),
                total_debt_usd=round(total_debt, 2),
                utilization_pct=round(util, 2),
                composite_score=comp.total_score,
                oracle_score=comp.components[0].raw_score,
                liquidity_score=comp.components[1].raw_score,
                concentration_score=comp.components[2].raw_score,
                cascade_score=comp.components[3].raw_score,
                near_liquidation_score=comp.components[4].raw_score,
                score_breakdown={"headline": comp.headline, "status": comp.status, "components": [c.model_dump() for c in comp.components]},
                hhi=conc.hhi,
                top1_share=conc.top1_share,
                top5_share=conc.top5_share,
                top10_share=conc.top10_share,
                contagion_exposure_usd=conc.contagion_exposure_usd,
                near_liquidation_count=len(near_liq),
                position_count=len(canon),
                data_source="live",
                updated_at=now,
            )
        )
        await session.commit()

    logger.info(
        "Live sync complete: block=%s oracles=%s positions=%s total_col=$%.2f total_debt=$%.2f",
        latest_block,
        len(live_oracles),
        len(live_positions),
        total_col,
        total_debt,
    )


if __name__ == "__main__":
    asyncio.run(sync_once())

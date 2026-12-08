"""Live Mode verification CLI (`make live-check`)."""

import asyncio
import sys

import httpx

from risk_engine.config import get_settings
from risk_engine.logging_config import redact_secrets

AAVE_V3_POOL = "0x87870Bca3F3fD6335C3F4ce8392D69350B4fA4E2"
# getUserAccountData(address) selector = 0xbf92857c
SELECTOR_GET_USER_ACCOUNT_DATA = "0xbf92857c"
SAMPLE_ADDRESSES = [
    "0x0000000000000000000000000000000000000001",
    "0x464C71f6c2F760DdA6093dCB91C24c39e5d6e18c",
    "0x87870Bca3F3fD6335C3F4ce8392D69350B4fA4E2",
]


async def _rpc(client: httpx.AsyncClient, url: str, method: str, params: list[object]) -> object:
    r = await client.post(url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    r.raise_for_status()
    data = r.json()
    if "error" in data:
        raise RuntimeError(str(data["error"]))
    return data["result"]


async def run_live_check() -> int:
    settings = get_settings()
    url = settings.effective_rpc_http
    if not url or "YOUR_ALCHEMY_KEY" in url:
        print("FAIL: RPC_URL_HTTP is not configured in .env")
        return 1

    print(f"Checking RPC: {redact_secrets(url)}")
    async with httpx.AsyncClient(timeout=15.0) as client:
        chain_hex = str(await _rpc(client, url, "eth_chainId", []))
        chain_id = int(chain_hex, 16)
        if chain_id != settings.chain_id:
            print(f"FAIL: chain_id={chain_id}, expected {settings.chain_id}")
            return 1
        print(f"PASS: eth_chainId = {chain_id}")

        blk_hex = str(await _rpc(client, url, "eth_blockNumber", []))
        latest_block = int(blk_hex, 16)
        print(f"PASS: eth_blockNumber = {latest_block}")

        for addr in SAMPLE_ADDRESSES:
            padded = addr.lower().replace("0x", "").rjust(64, "0")
            calldata = SELECTOR_GET_USER_ACCOUNT_DATA + padded
            res_hex = str(await _rpc(client, url, "eth_call", [{"to": AAVE_V3_POOL, "data": calldata}, "latest"]))
            raw = res_hex.replace("0x", "")
            # 6 uint256 slots: totalCollateralBase, totalDebtBase, availableBorrowsBase, currentLT, ltv, healthFactor
            if len(raw) >= 64 * 6:
                col_base = int(raw[0:64], 16) / 1e8
                debt_base = int(raw[64:128], 16) / 1e8
                lt_bps = int(raw[192:256], 16) / 10000.0
                onchain_hf = int(raw[320:384], 16) / 1e18
                computed_hf = (col_base * lt_bps) / debt_base if debt_base > 0 else onchain_hf
                diff = abs(computed_hf - onchain_hf)
                ok = debt_base == 0 or diff < 0.01
                status = "PASS" if ok else "FAIL"
                print(
                    f"{status}: {addr[:10]}... col=${col_base:,.2f} debt=${debt_base:,.2f} "
                    f"computed_hf={computed_hf:.4f} onchain_hf={onchain_hf:.4f}"
                )
                if not ok:
                    return 1
    print("LIVE CHECK PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run_live_check()))

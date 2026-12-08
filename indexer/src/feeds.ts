import { encodeFunctionData, decodeFunctionResult, parseAbi } from "viem";
import type { FailoverRpcManager } from "./rpc_client.js";

export interface MainnetFeedSpec {
  symbol: string;
  address: `0x${string}`;
  expectedDescription: string;
  decimals: number;
  heartbeatSeconds: number;
  deviationPct: number;
  uniswapV3Pool?: `0x${string}`;
  curvePool?: `0x${string}`;
}

export const MAINNET_FEEDS: MainnetFeedSpec[] = [
  {
    symbol: "ETH",
    address: "0x5f4eC3Df9cbd43714FE2740f5E3616155c5b8419",
    expectedDescription: "ETH / USD",
    decimals: 8,
    heartbeatSeconds: 3600,
    deviationPct: 0.5,
    uniswapV3Pool: "0x88e6A0c2dDD26FEEb64F039a2c41296FcB3f5640",
  },
  {
    symbol: "WBTC",
    address: "0xF4030086522a5bEEa4988F8cA5B36dbC97BeE88c",
    expectedDescription: "BTC / USD",
    decimals: 8,
    heartbeatSeconds: 3600,
    deviationPct: 1.0,
    uniswapV3Pool: "0xCBCdF9626bC03E24f779434178A73a0B4bad62eD",
  },
  {
    symbol: "wstETH",
    address: "0xCfE54B5cD566aB89272946F602D76Ea879CAb4a8",
    expectedDescription: "stETH / USD",
    decimals: 8,
    heartbeatSeconds: 3600,
    deviationPct: 0.5,
    curvePool: "0xDC24316b9AE028F1497c275EB9192a3Ea0f67022",
  },
  {
    symbol: "CRV",
    address: "0xCd627aA160A6fA45Eb793D19Ef54f5062F20f33f",
    expectedDescription: "CRV / USD",
    decimals: 8,
    heartbeatSeconds: 3600,
    deviationPct: 2.0,
    curvePool: "0x8301AE4fc9c624d1D396cbDAa1ed877821D7C511",
  },
  {
    symbol: "USDC",
    address: "0x8fFfFfd4AfB6115b954Bd326cbe7B4BA576818f6",
    expectedDescription: "USDC / USD",
    decimals: 8,
    heartbeatSeconds: 86400,
    deviationPct: 0.25,
    curvePool: "0xbEbc44782C7dB0a1A60Cb6fe97d0b483032FF1C7",
  },
];

const AGGREGATOR_ABI = parseAbi([
  "function decimals() view returns (uint8)",
  "function description() view returns (string)",
  "function latestRoundData() view returns (uint80, int256, uint256, uint256, uint80)",
]);

export async function verifyChainlinkFeeds(rpc: FailoverRpcManager): Promise<number> {
  let verified = 0;
  for (const feed of MAINNET_FEEDS) {
    try {
      const decData = encodeFunctionData({ abi: AGGREGATOR_ABI, functionName: "decimals" });
      const descData = encodeFunctionData({ abi: AGGREGATOR_ABI, functionName: "description" });
      const [decHex, descHex] = await Promise.all([
        rpc.rpcCall<`0x${string}`>("eth_call", [{ to: feed.address, data: decData }, "latest"]),
        rpc.rpcCall<`0x${string}`>("eth_call", [{ to: feed.address, data: descData }, "latest"]),
      ]);
      const dec = Number(decodeFunctionResult({ abi: AGGREGATOR_ABI, functionName: "decimals", data: decHex }));
      const desc = String(decodeFunctionResult({ abi: AGGREGATOR_ABI, functionName: "description", data: descHex }));
      if (dec !== feed.decimals || !desc.toLowerCase().includes(feed.expectedDescription.split(" ")[0].toLowerCase())) {
        console.warn(
          JSON.stringify({
            level: "WARN",
            event: "feed_mismatch",
            symbol: feed.symbol,
            expected: { decimals: feed.decimals, description: feed.expectedDescription },
            actual: { decimals: dec, description: desc },
          }),
        );
      } else {
        verified += 1;
      }
    } catch (err) {
      console.warn(JSON.stringify({ level: "WARN", event: "feed_verify_failed", symbol: feed.symbol, err: String(err) }));
    }
  }
  return verified;
}

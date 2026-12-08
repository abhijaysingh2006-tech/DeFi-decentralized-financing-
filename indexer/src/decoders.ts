import { decodeEventLog, parseAbi } from "viem";

export const AAVE_V3_ABI = parseAbi([
  "event Supply(address indexed reserve, address user, address indexed onBehalfOf, uint256 amount, uint16 indexed referralCode)",
  "event Borrow(address indexed reserve, address user, address indexed onBehalfOf, uint256 amount, uint8 interestRateMode, uint256 borrowRate, uint16 indexed referralCode)",
  "event LiquidationCall(address indexed collateralAsset, address indexed debtAsset, address indexed user, uint256 debtToCover, uint256 liquidatedCollateralAmount, address liquidator, bool receiveAToken)",
]);

export const COMPOUND_V3_ABI = parseAbi([
  "event SupplyCollateral(address indexed from, address indexed dst, address indexed asset, uint256 amount)",
  "event WithdrawCollateral(address indexed src, address indexed to, address indexed asset, uint256 amount)",
  "event AbsorbCollateral(address indexed absorber, address indexed borrower, address indexed asset, uint256 collateralAbsorbed, uint256 usdValue)",
]);

export const MORPHO_BLUE_ABI = parseAbi([
  "event SupplyCollateral(bytes32 indexed id, address indexed caller, address indexed onBehalf, uint256 assets)",
  "event Borrow(bytes32 indexed id, address caller, address indexed onBehalf, address indexed receiver, uint256 assets, uint256 shares)",
  "event Liquidate(bytes32 indexed id, address indexed caller, address indexed borrower, uint256 repaidAssets, uint256 repaidShares, uint256 seizedAssets, uint256 badDebtAssets, uint256 badDebtShares)",
]);

export const MAKER_CLIPPER_ABI = parseAbi([
  "event Kick(uint256 indexed id, uint256 top, uint256 tab, uint256 lot, address indexed usr, address indexed kpr, uint256 coin)",
]);

export interface RawLogInput {
  chainId: number;
  blockNumber: number;
  txHash: `0x${string}`;
  logIndex: number;
  data: `0x${string}`;
  topics: [`0x${string}`, ...`0x${string}`[]];
}

export interface CanonicalEvent {
  idempotencyKey: string;
  chainId: number;
  blockNumber: number;
  txHash: string;
  logIndex: number;
  protocolId: "aave_v3" | "compound_v3" | "maker" | "morpho_blue";
  marketId: string;
  walletAddress: string;
  eventType: string;
  args: Record<string, string | number | boolean>;
}

export function buildIdempotencyKey(
  chainId: number,
  blockNumber: number,
  txHash: string,
  logIndex: number,
): string {
  return `${chainId}:${blockNumber}:${txHash.toLowerCase()}:${logIndex}`;
}

function serializeArgs(args: Record<string, unknown>): Record<string, string | number | boolean> {
  const out: Record<string, string | number | boolean> = {};
  for (const [k, v] of Object.entries(args)) {
    if (typeof v === "bigint") out[k] = v.toString();
    else if (typeof v === "string" || typeof v === "number" || typeof v === "boolean") out[k] = v;
  }
  return out;
}

export function decodeProtocolLog(
  protocolId: CanonicalEvent["protocolId"],
  marketId: string,
  log: RawLogInput,
): CanonicalEvent | null {
  const abiMap = {
    aave_v3: AAVE_V3_ABI,
    compound_v3: COMPOUND_V3_ABI,
    morpho_blue: MORPHO_BLUE_ABI,
    maker: MAKER_CLIPPER_ABI,
  } as const;

  const decoded = decodeEventLog({
    abi: abiMap[protocolId],
    data: log.data,
    topics: log.topics,
  });

  const argsObj = serializeArgs((decoded.args ?? {}) as Record<string, unknown>);
  const wallet = String(
    argsObj.onBehalfOf ??
      argsObj.onBehalf ??
      argsObj.user ??
      argsObj.borrower ??
      argsObj.dst ??
      argsObj.usr ??
      "0x0000000000000000000000000000000000000000",
  ).toLowerCase();

  return {
    idempotencyKey: buildIdempotencyKey(log.chainId, log.blockNumber, log.txHash, log.logIndex),
    chainId: log.chainId,
    blockNumber: log.blockNumber,
    txHash: log.txHash.toLowerCase(),
    logIndex: log.logIndex,
    protocolId,
    marketId,
    walletAddress: wallet,
    eventType: decoded.eventName,
    args: argsObj,
  };
}

import Redis from "ioredis";
import { PROTOCOL_CONTRACTS } from "../ponder.config.js";
import { runBootstrapScan } from "./bootstrap.js";
import { decodeProtocolLog } from "./decoders.js";
import { verifyChainlinkFeeds } from "./feeds.js";
import { runPreflight } from "./preflight.js";
import { StreamPublisher } from "./publisher.js";
import { redactRpcUrl } from "./redact.js";
import { createReorgState, rollbackFromBlock, trackUnfinalizedEvent } from "./reorg.js";
import { FailoverRpcManager } from "./rpc_client.js";

async function main(): Promise<void> {
  const dataMode = process.env.DATA_MODE ?? "demo";
  const httpUrl = process.env.RPC_URL_HTTP || process.env.RPC_URL_ETHEREUM || "";
  const wsUrl = process.env.RPC_URL_WS || "";
  const fallbackHttp = process.env.RPC_URL_HTTP_FALLBACK || "";
  const expectedChainId = Number(process.env.CHAIN_ID ?? 1);
  const redisUrl = process.env.REDIS_URL ?? "redis://redis:6379/0";
  const finalityDepth = Number(process.env.FINALITY_DEPTH ?? process.env.REORG_FINALITY_DEPTH ?? 12);
  const maxRps = Number(process.env.RPC_MAX_REQUESTS_PER_SEC ?? 10);
  const maxBlockRange = Number(process.env.GETLOGS_MAX_BLOCK_RANGE ?? 10);
  const lookbackDays = Number(process.env.BOOTSTRAP_LOOKBACK_DAYS ?? 7);

  if (dataMode === "demo" || !httpUrl) {
    console.log(
      JSON.stringify({
        level: "INFO",
        service: "indexer",
        message: "DATA_MODE=demo or no RPC_URL_HTTP set; indexer idling in standby mode.",
      }),
    );
    setInterval(() => {}, 60_000);
    return;
  }

  const rpc = new FailoverRpcManager({
    primaryUrl: httpUrl,
    fallbackUrl: fallbackHttp,
    maxRps,
    maxBlockRange,
  });

  const preflight = await runPreflight(rpc, { httpUrl, wsUrl, expectedChainId });
  if (!preflight.ok || !preflight.latestBlock) {
    console.error(
      JSON.stringify({
        level: "ERROR",
        service: "indexer",
        event: "preflight_failed",
        remediation: preflight.remediation,
        checks: preflight.checks,
      }),
    );
    // Stay in waiting state instead of crash-looping
    setInterval(() => {}, 60_000);
    return;
  }

  const verifiedFeeds = await verifyChainlinkFeeds(rpc);
  console.log(JSON.stringify({ level: "INFO", service: "indexer", verifiedFeeds }));

  const redis = new Redis(redisUrl);
  const publisher = new StreamPublisher(redisUrl);

  const boot = await runBootstrapScan(rpc, {
    latestBlock: preflight.latestBlock,
    lookbackDays,
    onProgress: async (p) => {
      await redis.set("live:bootstrap_status", JSON.stringify(p), "EX", 3600);
      await redis.set("live:rpc_status", JSON.stringify(rpc.getStatus()), "EX", 300);
      console.log(JSON.stringify({ level: "INFO", event: "bootstrap_progress", ...p }));
    },
  });

  const reorgState = createReorgState(expectedChainId, finalityDepth);
  let lastBlock = boot.progress.currentBlock || preflight.latestBlock;

  setInterval(async () => {
    try {
      const hexBlk = await rpc.rpcCall<string>("eth_blockNumber", []);
      const currentBlock = Number.parseInt(hexBlk, 16);
      await redis.set("live:latest_block", String(currentBlock), "EX", 300);
      await redis.set("live:indexed_block", String(lastBlock), "EX", 300);
      await redis.set("live:rpc_status", JSON.stringify(rpc.getStatus()), "EX", 300);

      if (currentBlock < lastBlock) {
        const rolledBack = rollbackFromBlock(reorgState, currentBlock + 1);
        console.warn(JSON.stringify({ level: "WARN", event: "reorg_rollback", count: rolledBack.length }));
        lastBlock = currentBlock;
        return;
      }
      if (currentBlock <= lastBlock) return;

      const toBlock = Math.min(currentBlock, lastBlock + rpc.blockRange.getRange());
      const logs = await rpc.rpcCall<
        Array<{
          address: string;
          blockNumber: string;
          transactionHash: `0x${string}`;
          logIndex: string;
          data: `0x${string}`;
          topics: [`0x${string}`, ...`0x${string}`[]];
        }>
      >("eth_getLogs", [
        {
          address: [
            PROTOCOL_CONTRACTS.AaveV3Pool.address,
            PROTOCOL_CONTRACTS.CompoundV3CometUSDC.address,
            PROTOCOL_CONTRACTS.MorphoBlue.address,
          ],
          fromBlock: `0x${(lastBlock + 1).toString(16)}`,
          toBlock: `0x${toBlock.toString(16)}`,
        },
      ]);

      for (const log of logs ?? []) {
        if (!log.topics?.length) continue;
        const addr = log.address.toLowerCase();
        const proto =
          addr === PROTOCOL_CONTRACTS.AaveV3Pool.address.toLowerCase()
            ? "aave_v3"
            : addr === PROTOCOL_CONTRACTS.CompoundV3CometUSDC.address.toLowerCase()
              ? "compound_v3"
              : "morpho_blue";
        try {
          const ev = decodeProtocolLog(proto, `${proto}_core`, {
            chainId: expectedChainId,
            blockNumber: Number.parseInt(log.blockNumber, 16),
            txHash: log.transactionHash,
            logIndex: Number.parseInt(log.logIndex, 16),
            data: log.data,
            topics: log.topics,
          });
          if (ev) {
            trackUnfinalizedEvent(reorgState, ev);
            await publisher.publishEvent(ev);
          }
        } catch {
          // ignore unrelated signatures
        }
      }
      lastBlock = toBlock;
    } catch (err) {
      console.error(JSON.stringify({ level: "ERROR", service: "indexer", err: redactRpcUrl(String(err)) }));
    }
  }, 4000);
}

void main();

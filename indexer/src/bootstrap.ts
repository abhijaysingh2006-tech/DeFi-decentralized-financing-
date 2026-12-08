import { PROTOCOL_CONTRACTS } from "../ponder.config.js";
import type { FailoverRpcManager } from "./rpc_client.js";

export interface BootstrapProgress {
  status: "idle" | "bootstrapping" | "synced" | "waiting";
  progressPct: number;
  startBlock: number;
  currentBlock: number;
  targetBlock: number;
  discoveredWallets: number;
  lookbackDays: number;
}

export interface BootstrapCheckpoint {
  lastScannedBlock: number;
  wallets: Set<string>;
}

/**
 * Resumable, idempotent bootstrapper that scans recent Borrow/Supply logs
 * using adaptive block ranges and reports progress.
 */
export async function runBootstrapScan(
  rpc: FailoverRpcManager,
  opts: {
    latestBlock: number;
    lookbackDays: number;
    checkpoint?: BootstrapCheckpoint;
    onProgress?: (p: BootstrapProgress) => Promise<void> | void;
    maxChunks?: number;
  },
): Promise<{ checkpoint: BootstrapCheckpoint; progress: BootstrapProgress }> {
  const blocksPerDay = 7200; // ~12s Ethereum mainnet block time
  const lookbackBlocks = Math.max(10, opts.lookbackDays * blocksPerDay);
  const startBlock = Math.max(1, opts.latestBlock - lookbackBlocks);
  const checkpoint: BootstrapCheckpoint = opts.checkpoint ?? {
    lastScannedBlock: startBlock - 1,
    wallets: new Set<string>(),
  };

  let cursor = Math.max(startBlock, checkpoint.lastScannedBlock + 1);
  let chunks = 0;
  const maxChunks = opts.maxChunks ?? 50; // bounded per pass for fast resumable progress

  while (cursor <= opts.latestBlock && chunks < maxChunks) {
    const range = rpc.blockRange.getRange();
    const toBlock = Math.min(opts.latestBlock, cursor + range - 1);
    const logs = await rpc.rpcCall<Array<{ topics: string[] }>>("eth_getLogs", [
      {
        address: [
          PROTOCOL_CONTRACTS.AaveV3Pool.address,
          PROTOCOL_CONTRACTS.CompoundV3CometUSDC.address,
          PROTOCOL_CONTRACTS.MorphoBlue.address,
        ],
        fromBlock: `0x${cursor.toString(16)}`,
        toBlock: `0x${toBlock.toString(16)}`,
      },
    ]);

    for (const log of logs ?? []) {
      if (log.topics && log.topics.length >= 3) {
        const walletTopic = log.topics[2];
        if (walletTopic && walletTopic.length === 66) {
          checkpoint.wallets.add(`0x${walletTopic.slice(26)}`.toLowerCase());
        }
      }
    }

    checkpoint.lastScannedBlock = toBlock;
    cursor = toBlock + 1;
    chunks += 1;

    const pct = Math.min(100, Math.round(((toBlock - startBlock + 1) / (opts.latestBlock - startBlock + 1)) * 100));
    const progress: BootstrapProgress = {
      status: toBlock >= opts.latestBlock ? "synced" : "bootstrapping",
      progressPct: pct,
      startBlock,
      currentBlock: toBlock,
      targetBlock: opts.latestBlock,
      discoveredWallets: checkpoint.wallets.size,
      lookbackDays: opts.lookbackDays,
    };
    if (opts.onProgress) {
      await opts.onProgress(progress);
    }
  }

  const finalPct = cursor > opts.latestBlock ? 100 : Math.min(99, Math.round(((cursor - startBlock) / (opts.latestBlock - startBlock + 1)) * 100));
  return {
    checkpoint,
    progress: {
      status: cursor > opts.latestBlock ? "synced" : "bootstrapping",
      progressPct: finalPct,
      startBlock,
      currentBlock: checkpoint.lastScannedBlock,
      targetBlock: opts.latestBlock,
      discoveredWallets: checkpoint.wallets.size,
      lookbackDays: opts.lookbackDays,
    },
  };
}

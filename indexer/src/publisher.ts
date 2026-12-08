import Redis from "ioredis";
import type { CanonicalEvent } from "./decoders.js";

export const STREAM_EVENTS = "stream:events";

export class StreamPublisher {
  private redis: Redis;
  private seenKeys = new Set<string>();

  constructor(redisUrl: string) {
    this.redis = new Redis(redisUrl);
  }

  async publishEvent(event: CanonicalEvent): Promise<boolean> {
    if (this.seenKeys.has(event.idempotencyKey)) {
      return false;
    }
    this.seenKeys.add(event.idempotencyKey);
    if (this.seenKeys.size > 50_000) {
      // Bound in-memory LRU set
      const first = this.seenKeys.values().next().value;
      if (first) this.seenKeys.delete(first);
    }

    await this.redis.xadd(
      STREAM_EVENTS,
      "*",
      "data",
      JSON.stringify({
        event_type: "onchain_event",
        idempotency_key: event.idempotencyKey,
        chain_id: event.chainId,
        block_number: event.blockNumber,
        tx_hash: event.txHash,
        log_index: event.logIndex,
        protocol_id: event.protocolId,
        market_id: event.marketId,
        wallet_address: event.walletAddress,
        name: event.eventType,
        args: event.args,
      }),
    );
    return true;
  }

  async close(): Promise<void> {
    await this.redis.quit();
  }
}

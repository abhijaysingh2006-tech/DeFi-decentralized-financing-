import { redactRpcUrl } from "./redact.js";

export class TokenBucketLimiter {
  private tokens: number;
  private lastRefillMs: number;
  private readonly maxPerSec: number;
  private requestTimestamps: number[] = [];

  constructor(maxPerSec = 10) {
    this.maxPerSec = Math.max(1, maxPerSec);
    this.tokens = this.maxPerSec;
    this.lastRefillMs = Date.now();
  }

  async acquire(): Promise<void> {
    while (true) {
      const now = Date.now();
      const elapsedSec = (now - this.lastRefillMs) / 1000;
      if (elapsedSec > 0) {
        this.tokens = Math.min(this.maxPerSec, this.tokens + elapsedSec * this.maxPerSec);
        this.lastRefillMs = now;
      }
      if (this.tokens >= 1) {
        this.tokens -= 1;
        this.requestTimestamps.push(now);
        this.requestTimestamps = this.requestTimestamps.filter((t) => now - t <= 1000);
        return;
      }
      const waitMs = Math.ceil(((1 - this.tokens) / this.maxPerSec) * 1000);
      await new Promise((r) => setTimeout(r, Math.max(10, waitMs)));
    }
  }

  getCurrentRps(): number {
    const now = Date.now();
    this.requestTimestamps = this.requestTimestamps.filter((t) => now - t <= 1000);
    return this.requestTimestamps.length;
  }

  getMaxRps(): number {
    return this.maxPerSec;
  }
}

export class AdaptiveBlockRange {
  private current: number;
  private readonly maxRange: number;
  private successStreak = 0;

  constructor(initialMaxRange = 10) {
    this.maxRange = Math.max(1, initialMaxRange);
    this.current = this.maxRange;
  }

  getRange(): number {
    return this.current;
  }

  onRangeError(): number {
    this.successStreak = 0;
    this.current = Math.max(1, Math.floor(this.current / 2));
    return this.current;
  }

  onSuccess(): number {
    this.successStreak += 1;
    if (this.successStreak >= 10 && this.current < this.maxRange) {
      this.current = Math.min(this.maxRange, this.current + Math.max(1, Math.floor(this.current * 0.2)));
      this.successStreak = 0;
    }
    return this.current;
  }
}

export interface RpcStatusSnapshot {
  activeProvider: "primary" | "fallback";
  activeUrlRedacted: string;
  rpsCurrent: number;
  rpsLimit: number;
  effectiveBlockRange: number;
  rateLimit429Count1h: number;
}

export class FailoverRpcManager {
  readonly limiter: TokenBucketLimiter;
  readonly blockRange: AdaptiveBlockRange;
  private primaryUrl: string;
  private fallbackUrl: string;
  private activeProvider: "primary" | "fallback" = "primary";
  private timestamps429: number[] = [];

  constructor(opts: {
    primaryUrl: string;
    fallbackUrl?: string;
    maxRps?: number;
    maxBlockRange?: number;
  }) {
    this.primaryUrl = opts.primaryUrl;
    this.fallbackUrl = opts.fallbackUrl ?? "";
    this.limiter = new TokenBucketLimiter(opts.maxRps ?? 10);
    this.blockRange = new AdaptiveBlockRange(opts.maxBlockRange ?? 10);
  }

  getActiveUrl(): string {
    return this.activeProvider === "fallback" && this.fallbackUrl ? this.fallbackUrl : this.primaryUrl;
  }

  getStatus(): RpcStatusSnapshot {
    const now = Date.now();
    this.timestamps429 = this.timestamps429.filter((t) => now - t <= 3600_000);
    return {
      activeProvider: this.activeProvider,
      activeUrlRedacted: redactRpcUrl(this.getActiveUrl()),
      rpsCurrent: this.limiter.getCurrentRps(),
      rpsLimit: this.limiter.getMaxRps(),
      effectiveBlockRange: this.blockRange.getRange(),
      rateLimit429Count1h: this.timestamps429.length,
    };
  }

  async rpcCall<T = unknown>(method: string, params: unknown[] = []): Promise<T> {
    const maxAttempts = 4;
    let lastErr: unknown;

    for (let attempt = 1; attempt <= maxAttempts; attempt++) {
      await this.limiter.acquire();
      const url = this.getActiveUrl();
      try {
        const resp = await fetch(url, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ jsonrpc: "2.0", id: attempt, method, params }),
        });
        if (resp.status === 429) {
          this.timestamps429.push(Date.now());
          if (this.fallbackUrl && this.activeProvider === "primary") {
            this.activeProvider = "fallback";
            console.warn(
              JSON.stringify({
                level: "WARN",
                event: "rpc_failover",
                reason: "429",
                activeUrl: redactRpcUrl(this.getActiveUrl()),
              }),
            );
          }
          throw new Error(`HTTP 429 rate-limited from ${redactRpcUrl(url)}`);
        }
        if (!resp.ok) {
          throw new Error(`HTTP ${resp.status} from ${redactRpcUrl(url)}`);
        }
        const json = (await resp.json()) as { result?: T; error?: { code: number; message: string } };
        if (json.error) {
          const msg = json.error.message.toLowerCase();
          if (msg.includes("block range") || msg.includes("limit") || msg.includes("too many")) {
            this.blockRange.onRangeError();
          }
          throw new Error(`RPC error ${json.error.code}: ${json.error.message}`);
        }
        this.blockRange.onSuccess();
        return json.result as T;
      } catch (err) {
        lastErr = err;
        if (this.fallbackUrl && this.activeProvider === "primary") {
          this.activeProvider = "fallback";
        }
        if (attempt < maxAttempts) {
          const jitter = Math.random() * 200;
          const backoff = Math.min(4000, 250 * 2 ** (attempt - 1) + jitter);
          await new Promise((r) => setTimeout(r, backoff));
        }
      }
    }
    throw lastErr instanceof Error ? lastErr : new Error(String(lastErr));
  }
}

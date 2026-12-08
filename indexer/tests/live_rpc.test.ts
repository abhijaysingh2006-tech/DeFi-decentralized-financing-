import { describe, expect, it, vi } from "vitest";
import { runBootstrapScan } from "../src/bootstrap.js";
import { redactRpcUrl } from "../src/redact.js";
import { AdaptiveBlockRange, FailoverRpcManager, TokenBucketLimiter } from "../src/rpc_client.js";

describe("Live Mode RPC resilience & secret redaction", () => {
  it("redacts Alchemy /v2/ keys from HTTP and WS URLs", () => {
    const out = redactRpcUrl(
      "https://eth-mainnet.g.alchemy.com/v2/alch_secretKey99 and wss://eth-mainnet.g.alchemy.com/v2/alch_secretKey99",
    );
    expect(out).not.toContain("alch_secretKey99");
    expect(out).toContain("https://eth-mainnet.g.alchemy.com/v2/***");
    expect(out).toContain("wss://eth-mainnet.g.alchemy.com/v2/***");
  });

  it("shrinks adaptive getLogs block range on error and grows slowly on success", () => {
    const range = new AdaptiveBlockRange(10);
    expect(range.getRange()).toBe(10);
    expect(range.onRangeError()).toBe(5);
    expect(range.onRangeError()).toBe(2);
    for (let i = 0; i < 10; i++) range.onSuccess();
    expect(range.getRange()).toBe(3);
  });

  it("enforces token-bucket rate limiter and fails over on 429", async () => {
    const limiter = new TokenBucketLimiter(10);
    await limiter.acquire();
    expect(limiter.getMaxRps()).toBe(10);

    let calls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        calls += 1;
        if (url.includes("primary")) {
          return new Response("rate limited", { status: 429 });
        }
        return new Response(JSON.stringify({ jsonrpc: "2.0", id: 1, result: "0x1" }), { status: 200 });
      }),
    );

    const mgr = new FailoverRpcManager({
      primaryUrl: "https://primary.example/v2/secret123",
      fallbackUrl: "https://fallback.example/v2/secret456",
      maxRps: 50,
    });
    const res = await mgr.rpcCall<string>("eth_chainId", []);
    expect(res).toBe("0x1");
    expect(calls).toBeGreaterThanOrEqual(2);
    expect(mgr.getStatus().activeProvider).toBe("fallback");
    expect(mgr.getStatus().rateLimit429Count1h).toBe(1);
    vi.unstubAllGlobals();
  });

  it("resumes bootstrap scan from checkpoint idempotently", async () => {
    const fakeRpc = {
      blockRange: new AdaptiveBlockRange(5),
      rpcCall: vi.fn(async () => [
        { topics: ["0x0", "0x0", "0x0000000000000000000000000000000000000000000000000000000000000abc"] },
      ]),
    } as unknown as FailoverRpcManager;

    const pass1 = await runBootstrapScan(fakeRpc, {
      latestBlock: 100,
      lookbackDays: 1,
      maxChunks: 1,
    });
    expect(pass1.progress.status).toBe("bootstrapping");
    expect(pass1.checkpoint.wallets.has("0x0000000000000000000000000000000000000abc")).toBe(true);
    const blockAfterPass1 = pass1.checkpoint.lastScannedBlock;

    const pass2 = await runBootstrapScan(fakeRpc, {
      latestBlock: 100,
      lookbackDays: 1,
      checkpoint: pass1.checkpoint,
      maxChunks: 1,
    });
    expect(pass2.checkpoint.lastScannedBlock).toBeGreaterThan(blockAfterPass1);
  });
});

import { encodeAbiParameters, encodeEventTopics } from "viem";
import { describe, expect, it } from "vitest";
import { AAVE_V3_ABI, buildIdempotencyKey, decodeProtocolLog } from "../src/decoders.js";
import { createReorgState, rollbackFromBlock, trackUnfinalizedEvent } from "../src/reorg.js";

describe("decoders and reorg rollback", () => {
  it("decodes an Aave v3 Supply log with canonical idempotency key", () => {
    const reserve = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2";
    const user = "0x0000000000000000000000000000000000000001";
    const topics = encodeEventTopics({
      abi: AAVE_V3_ABI,
      eventName: "Supply",
      args: {
        reserve,
        onBehalfOf: user,
        referralCode: 0,
      },
    }) as [`0x${string}`, ...`0x${string}`[]];

    const data = encodeAbiParameters(
      [{ type: "address" }, { type: "uint256" }],
      [user, 1_000_000_000_000_000_000n],
    );

    const decoded = decodeProtocolLog("aave_v3", "aave_v3_core", {
      chainId: 1,
      blockNumber: 19_500_010,
      txHash: "0xabc123",
      logIndex: 4,
      data,
      topics,
    });

    expect(decoded).not.toBeNull();
    expect(decoded?.eventType).toBe("Supply");
    expect(decoded?.walletAddress).toBe(user.toLowerCase());
    expect(decoded?.idempotencyKey).toBe(buildIdempotencyKey(1, 19_500_010, "0xabc123", 4));
  });

  it("rolls back unfinalized events on chain reorg", () => {
    const state = createReorgState(1, 12);
    trackUnfinalizedEvent(state, {
      idempotencyKey: "1:100:0x1:0",
      chainId: 1,
      blockNumber: 100,
      txHash: "0x1",
      logIndex: 0,
      protocolId: "aave_v3",
      marketId: "aave_v3_core",
      walletAddress: "0x1",
      eventType: "Supply",
      args: {},
    });
    trackUnfinalizedEvent(state, {
      idempotencyKey: "1:102:0x2:0",
      chainId: 1,
      blockNumber: 102,
      txHash: "0x2",
      logIndex: 0,
      protocolId: "aave_v3",
      marketId: "aave_v3_core",
      walletAddress: "0x2",
      eventType: "Borrow",
      args: {},
    });

    const rolledBack = rollbackFromBlock(state, 102);
    expect(rolledBack).toHaveLength(1);
    expect(rolledBack[0].blockNumber).toBe(102);
    expect(state.unfinalizedEvents).toHaveLength(1);
    expect(state.rolledBackKeys.has("1:102:0x2:0")).toBe(true);
  });
});

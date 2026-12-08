import type { CanonicalEvent } from "./decoders.js";

export interface ReorgState {
  chainId: number;
  finalityDepth: number;
  latestBlock: number;
  unfinalizedEvents: CanonicalEvent[];
  rolledBackKeys: Set<string>;
}

export function createReorgState(chainId: number, finalityDepth = 12): ReorgState {
  return {
    chainId,
    finalityDepth,
    latestBlock: 0,
    unfinalizedEvents: [],
    rolledBackKeys: new Set<string>(),
  };
}

/**
 * Record a newly indexed event and prune events that are now finalized.
 */
export function trackUnfinalizedEvent(state: ReorgState, event: CanonicalEvent): void {
  if (event.blockNumber > state.latestBlock) {
    state.latestBlock = event.blockNumber;
  }
  state.unfinalizedEvents.push(event);
  const finalizedCutoff = state.latestBlock - state.finalityDepth;
  if (finalizedCutoff > 0) {
    state.unfinalizedEvents = state.unfinalizedEvents.filter((e) => e.blockNumber > finalizedCutoff);
  }
}

/**
 * Roll back all unfinalized events at or above `reorgBlockNumber`.
 * Returns the list of rolled-back events so downstream state can be reverted.
 */
export function rollbackFromBlock(state: ReorgState, reorgBlockNumber: number): CanonicalEvent[] {
  const rolledBack = state.unfinalizedEvents.filter((e) => e.blockNumber >= reorgBlockNumber);
  state.unfinalizedEvents = state.unfinalizedEvents.filter((e) => e.blockNumber < reorgBlockNumber);
  for (const ev of rolledBack) {
    state.rolledBackKeys.add(ev.idempotencyKey);
  }
  state.latestBlock = Math.max(0, reorgBlockNumber - 1);
  return rolledBack;
}

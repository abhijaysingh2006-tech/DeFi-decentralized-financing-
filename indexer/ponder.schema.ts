// Ponder internal tables are isolated in the `ponder` schema (configured via PONDER_SCHEMA).
export const PONDER_SCHEMA_NAME = process.env.PONDER_SCHEMA ?? "ponder";

export interface IndexedEventRow {
  chainId: number;
  blockNumber: number;
  txHash: string;
  logIndex: number;
  protocolId: string;
  marketId: string;
  walletAddress: string;
  eventType: string;
  payload: Record<string, unknown>;
}

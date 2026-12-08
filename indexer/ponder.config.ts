export const PONDER_CHAINS = {
  mainnet: {
    id: 1,
    transportUrl: process.env.RPC_URL_ETHEREUM ?? "",
    startBlock: Number(process.env.PONDER_START_BLOCK_ETHEREUM ?? 19000000),
  },
  arbitrum: {
    id: 42161,
    transportUrl: process.env.RPC_URL_ARBITRUM ?? "",
    startBlock: 180000000,
  },
  base: {
    id: 8453,
    transportUrl: process.env.RPC_URL_BASE ?? "",
    startBlock: 10000000,
  },
} as const;

export const PROTOCOL_CONTRACTS = {
  AaveV3Pool: {
    chainId: 1,
    address: "0x87870Bca3F3fD6335C3F4ce8392D69350B4fA4E2" as const,
  },
  CompoundV3CometUSDC: {
    chainId: 1,
    address: "0xc3d688B66703497DAA19211EEdff47f25384cdc3" as const,
  },
  MakerVat: {
    chainId: 1,
    address: "0x35D1b3F3D7966A1DFe207aa4514C12a259A0492B" as const,
  },
  MorphoBlue: {
    chainId: 1,
    address: "0xBBBBBbbBBb9cC5e90e3b3Af64bdAF62C37EEFFCb" as const,
  },
};

import { redactRpcUrl } from "./redact.js";
import type { FailoverRpcManager } from "./rpc_client.js";

export interface PreflightCheckItem {
  name: string;
  passed: boolean;
  detail: string;
}

export interface PreflightResult {
  ok: boolean;
  chainId?: number;
  latestBlock?: number;
  checks: PreflightCheckItem[];
  remediation?: string;
}

export async function runPreflight(
  rpc: FailoverRpcManager,
  opts: { httpUrl: string; wsUrl?: string; expectedChainId: number },
): Promise<PreflightResult> {
  const checks: PreflightCheckItem[] = [];
  const safeHttp = redactRpcUrl(opts.httpUrl);

  // 1. Validate URL format
  const urlOk = /^https?:\/\/.+/.test(opts.httpUrl);
  checks.push({
    name: "URL format",
    passed: urlOk,
    detail: urlOk ? safeHttp : "Invalid HTTP RPC URL format",
  });
  if (!urlOk) {
    return { ok: false, checks, remediation: "Set RPC_URL_HTTP to a valid https://... endpoint in .env." };
  }

  // 2. eth_chainId
  let chainId = 0;
  try {
    const hexChain = await rpc.rpcCall<string>("eth_chainId", []);
    chainId = Number.parseInt(hexChain, 16);
    const matches = chainId === opts.expectedChainId;
    checks.push({
      name: "eth_chainId",
      passed: matches,
      detail: matches ? `Chain ID ${chainId}` : `Expected ${opts.expectedChainId}, got ${chainId}`,
    });
    if (!matches) {
      return {
        ok: false,
        chainId,
        checks,
        remediation: `Wrong network: RPC returned chainId=${chainId}, expected CHAIN_ID=${opts.expectedChainId}.`,
      };
    }
  } catch (err) {
    const msg = redactRpcUrl(String(err));
    checks.push({ name: "eth_chainId", passed: false, detail: msg });
    const hint = msg.includes("401")
      ? "Check your Alchemy API key (HTTP 401 Unauthorized)."
      : msg.includes("429")
        ? "Rate limited (HTTP 429). Lower RPC_MAX_REQUESTS_PER_SEC or add RPC_URL_HTTP_FALLBACK."
        : "Check network connectivity and RPC_URL_HTTP in .env.";
    return { ok: false, checks, remediation: hint };
  }

  // 3. eth_blockNumber
  let latestBlock = 0;
  try {
    const hexBlk = await rpc.rpcCall<string>("eth_blockNumber", []);
    latestBlock = Number.parseInt(hexBlk, 16);
    checks.push({ name: "eth_blockNumber", passed: latestBlock > 0, detail: `Block #${latestBlock}` });
  } catch (err) {
    checks.push({ name: "eth_blockNumber", passed: false, detail: redactRpcUrl(String(err)) });
    return { ok: false, chainId, checks, remediation: "Failed to fetch latest block number." };
  }

  // 4. WebSocket check (optional)
  if (opts.wsUrl) {
    const wsOk = /^wss?:\/\/.+/.test(opts.wsUrl);
    checks.push({
      name: "WebSocket URL",
      passed: wsOk,
      detail: wsOk ? redactRpcUrl(opts.wsUrl) : "Invalid WS URL",
    });
  }

  console.log(
    JSON.stringify({
      level: "INFO",
      event: "preflight_summary",
      ok: true,
      checks,
    }),
  );

  return { ok: true, chainId, latestBlock, checks };
}

import { Lock, Search, ShieldCheck } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { apiFetch, formatUsd } from "../lib/api";
import { StatusBadge } from "./StatusBadge";
import { Term } from "./Term";

interface WalletSummary {
  address: string;
  overall_status: string;
  min_health_factor: number | null;
  total_collateral_usd: number;
  total_debt_usd: number;
  eth_15_drop_at_risk: boolean;
  eth_15_drop_message: string;
  plain_english: string;
  positions: Array<{
    chain_id: number;
    protocol_id: string;
    market_id: string;
    collateral_usd: number;
    debt_usd: number;
    health_factor: number;
    risk_tier: string;
    shocked_15_hf: number;
  }>;
}

const ETH_ADDR_RE = /^0x[0-9a-fA-F]{40}$/;
const ENS_RE = /^[a-zA-Z0-9-]+\.eth$/;
const SAMPLE_WALLET = "0x0000000000000000000000000000000000000001";

export function validateWalletAddress(input: string, dataMode: string): string | null {
  const trimmed = input.trim();
  if (!trimmed) return "Please paste an Ethereum wallet address (0x...).";
  if (ETH_ADDR_RE.test(trimmed)) return null;
  if (dataMode === "live" && ENS_RE.test(trimmed)) return null;
  return dataMode === "live"
    ? "Enter a valid 42-character 0x address or .eth ENS name."
    : "Enter a valid 42-character 0x Ethereum address.";
}

export function CheckMyWallet({ dataMode = "demo" }: { dataMode?: string }) {
  const [input, setInput] = useState("");
  const [validationErr, setValidationErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<WalletSummary | null>(null);
  const [apiErr, setApiErr] = useState<string | null>(null);

  const runCheck = async (addr: string) => {
    const err = validateWalletAddress(addr, dataMode);
    setValidationErr(err);
    setApiErr(null);
    if (err) return;

    setLoading(true);
    try {
      const data = await apiFetch<WalletSummary>(`/v1/wallets/${encodeURIComponent(addr.trim())}/summary`);
      setResult(data);
    } catch (e) {
      setApiErr(String(e));
    } finally {
      setLoading(false);
    }
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    void runCheck(input);
  };

  return (
    <section
      aria-label="Check my wallet"
      className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-bold text-slate-900 dark:text-white">
            <ShieldCheck className="h-5 w-5 text-indigo-600" /> Check my wallet
          </h2>
          <p className="mt-0.5 text-sm text-slate-600 dark:text-slate-300">
            See your <Term id="health-factor" /> across all lending protocols and whether a 15% ETH drop puts you at risk.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            setInput(SAMPLE_WALLET);
            void runCheck(SAMPLE_WALLET);
          }}
          className="rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 dark:border-indigo-900 dark:bg-indigo-950/60 dark:text-indigo-300"
        >
          Try sample demo wallet
        </button>
      </div>

      <form onSubmit={onSubmit} className="mt-4 flex flex-col gap-2 sm:flex-row">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-slate-400" />
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={dataMode === "live" ? "Paste 0x address or ENS name (vitalik.eth)" : "Paste 0x wallet address"}
            aria-label="Wallet address to check"
            className="w-full rounded-lg border border-slate-300 bg-slate-50 py-2.5 pl-9 pr-3 font-mono text-sm focus:border-indigo-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800"
          />
        </div>
        <button
          type="submit"
          disabled={loading}
          className="rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
        >
          {loading ? "Checking..." : "Check Safety"}
        </button>
      </form>

      <p className="mt-2 flex items-center gap-1.5 text-xs text-slate-500 dark:text-slate-400">
        <Lock className="h-3.5 w-3.5" />
        We only read public blockchain data. No wallet connect, no signing, no private keys.
      </p>

      {validationErr && <p className="mt-2 text-sm font-medium text-rose-600">{validationErr}</p>}
      {apiErr && <p className="mt-2 text-sm font-medium text-rose-600">{apiErr}</p>}

      {result && (
        <div className="mt-4 space-y-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4 dark:border-slate-800 dark:bg-slate-800/40">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <StatusBadge status={result.overall_status} showDot />
              <span className="font-semibold text-slate-900 dark:text-white">{result.plain_english}</span>
            </div>
            <span className="text-xs text-slate-500">
              Total Debt: <strong>{formatUsd(result.total_debt_usd)}</strong>
            </span>
          </div>

          <div
            className={`rounded-lg border p-3 text-sm font-medium ${
              result.eth_15_drop_at_risk
                ? "border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-200"
                : "border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-200"
            }`}
          >
            {result.eth_15_drop_message}
          </div>

          {result.positions.length > 0 && (
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
              {result.positions.map((p) => (
                <Link
                  key={`${p.chain_id}-${p.protocol_id}-${p.market_id}`}
                  to={`/wallets/${p.chain_id}/${p.protocol_id}/${result.address}`}
                  className="rounded-lg border border-slate-200 bg-white p-3 text-xs transition hover:border-indigo-400 dark:border-slate-700 dark:bg-slate-900"
                >
                  <div className="flex items-center justify-between font-semibold">
                    <span>{p.protocol_id}</span>
                    <StatusBadge status={p.risk_tier} showDot />
                  </div>
                  <div className="mt-1 text-slate-600 dark:text-slate-300">
                    HF: <strong>{p.health_factor.toFixed(2)}</strong> • Debt {formatUsd(p.debt_usd)}
                  </div>
                </Link>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}

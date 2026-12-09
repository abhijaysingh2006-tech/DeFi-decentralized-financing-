import { useQuery } from "@tanstack/react-query";
import { useRef } from "react";
import { useParams } from "react-router-dom";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { HelpCard } from "../components/HelpCard";
import { PlainEnglishCard } from "../components/PlainEnglishCard";
import { ShareExportBar } from "../components/ShareExportBar";
import { StatusBadge } from "../components/StatusBadge";
import { Term } from "../components/Term";
import { useDataMode } from "../hooks/useDataMode";
import { apiFetch, formatUsd } from "../lib/api";
import { narrateWallet } from "../lib/narrative";

interface WalletDetail {
  data_freshness_seconds?: number;
  wallet_address: string;
  protocol_id: string;
  collateral_usd: number;
  debt_usd: number;
  weighted_lt: number;
  health_factor: number;
  risk_tier: string;
  liquidation_prices: Record<string, number>;
  collaterals: Record<string, number>;
  debts: Record<string, number>;
  trajectory: Array<{ ts: string; health_factor: number }>;
}

export function WalletInspectorPage() {
  const { chain = "1", protocol = "aave_v3", wallet = "" } = useParams();
  const { dataMode, setDataMode, isLiveAvailable, t } = useDataMode();
  const chartRef = useRef<HTMLDivElement>(null);

  const q = useQuery({
    queryKey: ["wallet", dataMode, chain, protocol, wallet],
    queryFn: () => apiFetch<WalletDetail>(`/v1/positions/${chain}/${protocol}/${wallet}`, { dataMode }),
    enabled: Boolean(wallet),
  });

  if (q.isLoading) {
    return <div className="h-64 animate-pulse rounded-xl bg-slate-200 dark:bg-slate-800" />;
  }
  if (q.isError || !q.data) {
    const otherMode = dataMode === "demo" ? "live" : "demo";
    const canSwitchOther = otherMode === "demo" || isLiveAvailable;
    return (
      <HelpCard title={dataMode === "demo" ? t.notFoundInDemo : t.notFoundInLive}>
        <p className="text-sm text-slate-600 dark:text-slate-300">
          Position for <span className="font-mono">{wallet}</span> on {protocol} was not found in{" "}
          <strong>{dataMode}</strong> mode.
        </p>
        {canSwitchOther && (
          <button
            type="button"
            onClick={() => setDataMode(otherMode)}
            className="mt-3 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
          >
            {otherMode === "demo" ? t.switchToDemo : t.switchToLive}
          </button>
        )}
      </HelpCard>
    );
  }

  const w = q.data;
  const narrative = narrateWallet(w);

  return (
    <div className="space-y-6">
      <PlainEnglishCard
        status={narrative.status}
        summary={narrative.summary}
        freshnessSeconds={w.data_freshness_seconds}
      />

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
        <div>
          <p className="text-xs uppercase text-slate-500">{w.protocol_id} • Chain {chain}</p>
          <h1 className="font-mono text-lg font-bold break-all">{w.wallet_address}</h1>
        </div>
        <div className="flex items-center gap-3">
          <div className="text-right">
            <div className="text-xs text-slate-500"><Term id="health-factor" /></div>
            <div className="text-2xl font-extrabold">{w.health_factor.toFixed(3)}</div>
          </div>
          <StatusBadge status={w.risk_tier} showDot />
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2" ref={chartRef}>
        <HelpCard
          title={<span><Term id="health-factor" /> Trajectory</span>}
          helpText="Shows how this wallet's Health Factor has moved over time relative to the 1.0 liquidation line."
          freshnessSeconds={w.data_freshness_seconds}
          action={<ShareExportBar chartRef={chartRef} filename="wallet-trajectory.png" />}
        >
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={w.trajectory}>
                <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                <XAxis dataKey="ts" tickFormatter={(v) => new Date(v).toLocaleTimeString()} fontSize={11} />
                <YAxis domain={[0.8, "auto"]} fontSize={11} />
                <Tooltip labelFormatter={(v) => new Date(v).toLocaleString()} />
                <ReferenceLine y={1.0} stroke="#e11d48" strokeDasharray="4 4" label="Liquidation (1.0)" />
                <Line type="monotone" dataKey="health_factor" stroke="#4f46e5" strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </HelpCard>

        <HelpCard title="What Price Drop Liquidates This Wallet?" helpText="Estimated asset price at which this wallet's Health Factor reaches 1.0, holding other assets constant.">
          <div className="space-y-3">
            {Object.entries(w.liquidation_prices).map(([asset, liqPrice]) => (
              <div key={asset} className="flex items-center justify-between rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                <div>
                  <span className="font-semibold">{asset}</span>
                  <p className="text-xs text-slate-500">Collateral: {formatUsd(w.collaterals[asset] ?? 0)}</p>
                </div>
                <div className="text-right">
                  <div className="font-bold text-rose-600 dark:text-rose-400">${liqPrice.toLocaleString(undefined, { maximumFractionDigits: 2 })}</div>
                  <div className="text-xs text-slate-500">Liquidation price</div>
                </div>
              </div>
            ))}
            <div className="rounded-lg bg-slate-50 p-3 text-sm dark:bg-slate-800/60">
              Total Collateral: <strong>{formatUsd(w.collateral_usd)}</strong> • Total Debt: <strong>{formatUsd(w.debt_usd)}</strong>
            </div>
          </div>
        </HelpCard>
      </div>
    </div>
  );
}

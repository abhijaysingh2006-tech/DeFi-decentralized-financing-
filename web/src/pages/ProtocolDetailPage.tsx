import { useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Download } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { HelpCard } from "../components/HelpCard";
import { PlainEnglishCard } from "../components/PlainEnglishCard";
import { ShareExportBar } from "../components/ShareExportBar";
import { StatusBadge } from "../components/StatusBadge";
import { Term } from "../components/Term";
import { useDataMode } from "../hooks/useDataMode";
import { useUserMode } from "../hooks/useUserMode";
import { apiFetch, formatUsd } from "../lib/api";
import { narrateProtocol } from "../lib/narrative";

const PROTOCOLS = [
  { id: "aave_v3", label: "Aave v3" },
  { id: "compound_v3", label: "Compound v3" },
  { id: "maker", label: "MakerDAO / Sky" },
  { id: "morpho_blue", label: "Morpho Blue" },
];

interface ProtocolSummary {
  data_freshness_seconds?: number;
  protocol_id: string;
  total_collateral_usd: number;
  total_debt_usd: number;
  utilization_pct: number;
  composite_score: number;
  status: string;
  hhi: number;
  top1_share: number;
  top5_share: number;
  top10_share: number;
  contagion_exposure_usd: number;
  near_liquidation_count: number;
  position_count: number;
}

interface PositionsResp {
  total: number;
  items: Array<{
    chain_id: number;
    protocol_id: string;
    wallet_address: string;
    collateral_usd: number;
    debt_usd: number;
    health_factor: number;
    hf_slope_per_hour: number;
    estimated_ttl_hours: number | null;
    risk_tier: string;
  }>;
}

export function ProtocolDetailPage() {
  const { id = "aave_v3" } = useParams();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const { isAdvanced } = useUserMode();
  const tierFilter = searchParams.get("tier") ?? "";
  const sortBy = (searchParams.get("sort") === "debt_usd" ? "debt_usd" : "health_factor") as
    | "health_factor"
    | "debt_usd";

  const setTierFilter = (val: string) => {
    const next = new URLSearchParams(searchParams);
    if (val) next.set("tier", val);
    else next.delete("tier");
    setSearchParams(next, { replace: true });
  };

  const setSortBy = (val: "health_factor" | "debt_usd") => {
    const next = new URLSearchParams(searchParams);
    next.set("sort", val);
    setSearchParams(next, { replace: true });
  };

  const { dataMode, setDataMode, isLiveAvailable, t } = useDataMode();
  const summaryQ = useQuery({
    queryKey: ["protocol-summary", dataMode, id],
    queryFn: () => apiFetch<ProtocolSummary>(`/v1/protocols/${id}/summary`, { dataMode }),
  });

  const positionsQ = useQuery({
    queryKey: ["protocol-positions", dataMode, id, tierFilter, sortBy],
    queryFn: () => {
      const q = new URLSearchParams({ limit: "50", sort_by: sortBy });
      if (tierFilter) q.set("tier", tierFilter);
      return apiFetch<PositionsResp>(`/v1/protocols/${id}/positions?${q.toString()}`, { dataMode });
    },
  });

  const exportCsv = () => {
    const items = positionsQ.data?.items ?? [];
    const header = "wallet,collateral_usd,debt_usd,health_factor,slope_per_hour,risk_tier\n";
    const body = items
      .map((p) => `${p.wallet_address},${p.collateral_usd},${p.debt_usd},${p.health_factor},${p.hf_slope_per_hour},${p.risk_tier}`)
      .join("\n");
    const blob = new Blob([header + body], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${id}-positions.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const s = summaryQ.data;
  const narrative = narrateProtocol(s);

  return (
    <div className="space-y-6">
      <PlainEnglishCard
        status={narrative.status}
        summary={narrative.summary}
        freshnessSeconds={s?.data_freshness_seconds}
      />

      {summaryQ.isError && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
          <span>
            <strong>{id}</strong>: {dataMode === "demo" ? t.notFoundInDemo : t.notFoundInLive}.
          </span>
          {(dataMode === "live" || isLiveAvailable) && (
            <button
              type="button"
              onClick={() => setDataMode(dataMode === "live" ? "demo" : "live")}
              className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              {dataMode === "live" ? t.switchToDemo : t.switchToLive}
            </button>
          )}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          {PROTOCOLS.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => navigate(`/protocols/${p.id}`)}
              className={`rounded-lg px-4 py-2 text-sm font-semibold transition ${
                id === p.id
                  ? "bg-indigo-600 text-white"
                  : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300"
              }`}
            >
              {p.label}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-2">
          <ShareExportBar filename={`${id}-summary.png`} />
          {s && <StatusBadge status={s.status} showDot />}
        </div>
      </div>

      {/* Key Metrics */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <HelpCard
          title="Total Collateral"
          helpText="Total USD value deposited as loan backing."
          freshnessSeconds={s?.data_freshness_seconds}
          isLoading={summaryQ.isLoading}
          error={summaryQ.error}
          onRetry={() => void summaryQ.refetch()}
        >
          <div className="text-2xl font-bold">{s ? formatUsd(s.total_collateral_usd) : "--"}</div>
          <p className="mt-1 text-xs text-slate-500">{s ? `${s.position_count.toLocaleString()} active positions` : ""}</p>
        </HelpCard>
        <HelpCard
          title={<span>Total Borrowed (<Term id="utilization" />)</span>}
          helpText="Total USD debt owed by borrowers."
          freshnessSeconds={s?.data_freshness_seconds}
          isLoading={summaryQ.isLoading}
        >
          <div className="text-2xl font-bold">{s ? formatUsd(s.total_debt_usd) : "--"}</div>
          <p className="mt-1 text-xs text-slate-500">{s ? `${s.utilization_pct.toFixed(1)}% utilization` : ""}</p>
        </HelpCard>
        <HelpCard
          title={<span><Term id="whale" /> Dominance (Top 5)</span>}
          helpText="Share of all protocol debt held by the 5 largest borrowers."
          freshnessSeconds={s?.data_freshness_seconds}
          isLoading={summaryQ.isLoading}
        >
          <div className="text-2xl font-bold">{s ? `${(s.top5_share * 100).toFixed(1)}%` : "--"}</div>
          <p className="mt-1 text-xs text-slate-500">
            {s
              ? isAdvanced
                ? `HHI ${s.hhi.toFixed(4)} • Top 1: ${(s.top1_share * 100).toFixed(1)}%`
                : `Top 1 borrower: ${(s.top1_share * 100).toFixed(1)}%`
              : ""}
          </p>
        </HelpCard>
        <HelpCard
          title={<span>Near <Term id="liquidation" /></span>}
          helpText="Positions with Health Factor below 1.20."
          freshnessSeconds={s?.data_freshness_seconds}
          isLoading={summaryQ.isLoading}
        >
          <div className="text-2xl font-bold">{s ? s.near_liquidation_count : "--"}</div>
          <p className="mt-1 text-xs text-slate-500">
            {isAdvanced ? `Contagion exp: ${s ? formatUsd(s.contagion_exposure_usd) : "--"}` : "Loans below 1.20 buffer"}
          </p>
        </HelpCard>
      </div>

      {/* Closest to Liquidation Table */}
      <HelpCard
        title={<span>Positions Closest to <Term id="liquidation" /></span>}
        helpText="Sorted by lowest Health Factor. Click any wallet address to inspect its trajectory and liquidation prices."
        freshnessSeconds={s?.data_freshness_seconds}
        isLoading={positionsQ.isLoading}
        error={positionsQ.error}
        onRetry={() => void positionsQ.refetch()}
        isEmpty={!positionsQ.isLoading && (positionsQ.data?.items.length ?? 0) === 0}
        emptyMessage="No matching positions found."
        action={
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={tierFilter}
              onChange={(e) => setTierFilter(e.target.value)}
              aria-label="Filter by risk tier"
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs dark:border-slate-700 dark:bg-slate-800"
            >
              <option value="">All Tiers</option>
              <option value="Critical">Critical</option>
              <option value="Danger">Danger</option>
              <option value="Watch">Watch</option>
              <option value="Safe">Safe</option>
            </select>
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as "health_factor" | "debt_usd")}
              aria-label="Sort positions"
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs dark:border-slate-700 dark:bg-slate-800"
            >
              <option value="health_factor">Lowest Health Factor</option>
              <option value="debt_usd">Largest Debt</option>
            </select>
            <button
              type="button"
              onClick={exportCsv}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium hover:bg-slate-50 dark:border-slate-700"
            >
              <Download className="h-3.5 w-3.5" /> CSV
            </button>
          </div>
        }
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase text-slate-500 dark:border-slate-800">
              <tr>
                <th className="py-2 pr-4">Wallet</th>
                <th className="py-2 pr-4">Collateral</th>
                <th className="py-2 pr-4">Debt</th>
                <th className="py-2 pr-4"><Term id="health-factor" /></th>
                {isAdvanced && <th className="py-2 pr-4">Slope (/hr)</th>}
                <th className="py-2 pr-4">Est. Time Left</th>
                <th className="py-2">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {(positionsQ.data?.items ?? []).map((p) => (
                <tr key={p.wallet_address} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                  <td className="py-2.5 pr-4 font-mono text-xs">
                    <Link
                      to={`/wallets/${p.chain_id}/${p.protocol_id}/${p.wallet_address}`}
                      className="text-indigo-600 hover:underline dark:text-indigo-400"
                    >
                      {p.wallet_address.slice(0, 10)}...{p.wallet_address.slice(-6)}
                    </Link>
                  </td>
                  <td className="py-2.5 pr-4 tabular-nums">{formatUsd(p.collateral_usd)}</td>
                  <td className="py-2.5 pr-4 tabular-nums">{formatUsd(p.debt_usd)}</td>
                  <td className="py-2.5 pr-4 font-bold tabular-nums">{p.health_factor.toFixed(3)}</td>
                  {isAdvanced && (
                    <td className="py-2.5 pr-4">
                      {p.hf_slope_per_hour < -0.005 ? (
                        <span className="inline-flex items-center text-rose-600">
                          <ArrowDown className="h-3.5 w-3.5" /> {p.hf_slope_per_hour.toFixed(3)}/h
                        </span>
                      ) : p.hf_slope_per_hour > 0.005 ? (
                        <span className="inline-flex items-center text-emerald-600">
                          <ArrowUp className="h-3.5 w-3.5" /> +{p.hf_slope_per_hour.toFixed(3)}/h
                        </span>
                      ) : (
                        <span className="text-slate-400">Stable</span>
                      )}
                    </td>
                  )}
                  <td className="py-2.5 pr-4 text-xs text-slate-500">
                    {p.estimated_ttl_hours !== null ? `${p.estimated_ttl_hours.toFixed(1)}h` : "—"}
                  </td>
                  <td className="py-2.5">
                    <StatusBadge status={p.risk_tier} showDot />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </HelpCard>
    </div>
  );
}

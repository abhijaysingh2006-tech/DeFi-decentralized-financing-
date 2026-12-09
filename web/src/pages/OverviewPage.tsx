import { useQuery } from "@tanstack/react-query";
import { ArrowRight, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CheckMyWallet } from "../components/CheckMyWallet";
import { EcosystemHeatmap, type HeatmapRowData } from "../components/EcosystemHeatmap";
import { HelpCard } from "../components/HelpCard";
import { PlainEnglishCard } from "../components/PlainEnglishCard";
import { ShareExportBar } from "../components/ShareExportBar";
import { StatusBadge } from "../components/StatusBadge";
import { Term } from "../components/Term";
import { apiFetch, formatUsd } from "../lib/api";
import { narrateOverview } from "../lib/narrative";

interface HeatmapApiResp {
  as_of: string;
  data_freshness_seconds: number;
  data_mode: string;
  overall_score: number;
  overall_status: string;
  headline: string;
  coverage_note?: string;
  rows: HeatmapRowData[];
}

interface AlertsApiResp {
  alerts: Array<{
    id: number;
    severity: string;
    status: string;
    message: string;
    created_at: string;
  }>;
}

interface SummaryExplainResp {
  composite_score: number;
  status: string;
  score_breakdown: {
    headline?: string;
    components?: Array<{
      name: string;
      label: string;
      raw_score: number;
      weight_pct: number;
      contribution: number;
      explanation: string;
    }>;
  };
}

export function OverviewPage() {
  const [explainRow, setExplainRow] = useState<HeatmapRowData | null>(null);

  const heatmapQ = useQuery({
    queryKey: ["heatmap"],
    queryFn: () => apiFetch<HeatmapApiResp>("/v1/protocols/heatmap"),
    refetchInterval: 10_000,
  });

  const alertsQ = useQuery({
    queryKey: ["alerts"],
    queryFn: () => apiFetch<AlertsApiResp>("/v1/alerts?limit=5"),
    refetchInterval: 10_000,
  });

  const explainQ = useQuery({
    queryKey: ["explain", explainRow?.protocol_id],
    queryFn: () => apiFetch<SummaryExplainResp>(`/v1/protocols/${explainRow!.protocol_id}/summary`),
    enabled: Boolean(explainRow),
  });

  const data = heatmapQ.data;
  const rows = data?.rows ?? [];
  const narrative = narrateOverview(data);

  const topWatch = [...rows]
    .sort((a, b) => b.composite_score - a.composite_score)
    .slice(0, 5);

  const totalCollateral = rows.reduce((sum, r) => sum + r.total_collateral_usd, 0);
  const totalDebt = rows.reduce((sum, r) => sum + r.total_debt_usd, 0);
  const activeAlertsCount = alertsQ.data?.alerts.length ?? 0;

  useEffect(() => {
    if (!explainRow) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setExplainRow(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [explainRow]);

  return (
    <div className="space-y-6">
      <PlainEnglishCard
        status={narrative.status}
        summary={narrative.summary}
        freshnessSeconds={data?.data_freshness_seconds}
      />

      <CheckMyWallet dataMode={data?.data_mode} />

      {/* Hero Question */}
      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">
              Is the DeFi lending market safe right now?
            </p>
            {heatmapQ.isLoading ? (
              <div className="mt-2 h-7 w-80 animate-pulse rounded bg-slate-200 dark:bg-slate-800" />
            ) : heatmapQ.isError ? (
              <p className="mt-2 text-base text-rose-600">Unable to load market status. Check API connection.</p>
            ) : (
              <h1 className="mt-1 text-2xl font-bold text-slate-900 dark:text-white">{data?.headline}</h1>
            )}
          </div>

          <div className="flex items-center gap-4 rounded-xl border border-slate-200 bg-slate-50 px-5 py-3 dark:border-slate-800 dark:bg-slate-800/60">
            <div>
              <div className="text-xs text-slate-500">Overall Risk Score</div>
              <div className="text-3xl font-extrabold tabular-nums">
                {data ? data.overall_score.toFixed(1) : "--"}
                <span className="text-sm font-normal text-slate-500"> / 100</span>
              </div>
            </div>
            {data && <StatusBadge status={data.overall_status} showDot />}
          </div>
        </div>

        {/* KPI Strip */}
        <div className="mt-5 grid gap-3 border-t border-slate-100 pt-4 sm:grid-cols-2 lg:grid-cols-4 dark:border-slate-800">
          <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 px-4 py-3 dark:border-slate-800 dark:bg-slate-800/40">
            <div className="text-xs font-medium text-slate-500 dark:text-slate-400">Protocols Tracked</div>
            <div className="mt-1 text-xl font-bold tabular-nums text-slate-900 dark:text-white">
              {rows.length}
            </div>
          </div>
          <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 px-4 py-3 dark:border-slate-800 dark:bg-slate-800/40">
            <div className="text-xs font-medium text-slate-500 dark:text-slate-400">Total Collateral</div>
            <div className="mt-1 text-xl font-bold tabular-nums text-slate-900 dark:text-white">
              {data ? formatUsd(totalCollateral) : "--"}
            </div>
          </div>
          <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 px-4 py-3 dark:border-slate-800 dark:bg-slate-800/40">
            <div className="text-xs font-medium text-slate-500 dark:text-slate-400">Total Borrowed Debt</div>
            <div className="mt-1 text-xl font-bold tabular-nums text-slate-900 dark:text-white">
              {data ? formatUsd(totalDebt) : "--"}
            </div>
          </div>
          <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 px-4 py-3 dark:border-slate-800 dark:bg-slate-800/40">
            <div className="text-xs font-medium text-slate-500 dark:text-slate-400">Recent Alerts</div>
            <div className="mt-1 flex items-center justify-between">
              <span className="text-xl font-bold tabular-nums text-slate-900 dark:text-white">{activeAlertsCount}</span>
              <Link to="/alerts" className="text-xs font-semibold text-indigo-600 hover:underline dark:text-indigo-400">
                Inspect
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* Ecosystem Heatmap */}
      <HelpCard
        title="Ecosystem Risk Heatmap"
        helpText="Each row is a lending protocol and each column is a risk dimension (0 = safest, 100 = riskiest). Click any cell or composite score to see 'Why is this score X?'."
        freshnessSeconds={data?.data_freshness_seconds}
        isLoading={heatmapQ.isLoading}
        error={heatmapQ.error}
        onRetry={() => void heatmapQ.refetch()}
        isEmpty={!heatmapQ.isLoading && rows.length === 0}
        emptyMessage="No protocol metrics available yet."
        action={<ShareExportBar filename="ecosystem-heatmap.png" />}
      >
        <EcosystemHeatmap rows={rows} onSelectScore={(row) => setExplainRow(row)} />
        {data?.coverage_note && (
          <p className="mt-3 text-xs text-slate-500 dark:text-slate-400">
            Coverage: {data.coverage_note}
          </p>
        )}
      </HelpCard>

      {/* Bottom Grid: Top 5 Things to Watch + Latest Alerts */}
      <div className="grid gap-6 lg:grid-cols-2">
        <HelpCard
          title="Top 5 Things to Watch"
          helpText="Protocols ranked highest by composite risk score right now."
          freshnessSeconds={data?.data_freshness_seconds}
          isLoading={heatmapQ.isLoading}
          error={heatmapQ.error}
          onRetry={() => void heatmapQ.refetch()}
          isEmpty={!heatmapQ.isLoading && topWatch.length === 0}
          emptyMessage="No active risks to display."
        >
          <ul className="space-y-3">
            {topWatch.map((item) => (
              <li
                key={item.protocol_id}
                className="flex items-center justify-between rounded-lg border border-slate-100 p-3 dark:border-slate-800"
              >
                <div>
                  <Link to={`/protocols/${item.protocol_id}`} className="font-semibold hover:text-indigo-600">
                    {item.protocol_name}
                  </Link>
                  <p className="text-xs text-slate-500">
                    {formatUsd(item.total_debt_usd)} debt • Score {item.composite_score.toFixed(1)}/100
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge status={item.status} showDot />
                  <Link
                    to={`/protocols/${item.protocol_id}`}
                    className="rounded p-1 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
                    aria-label={`Open ${item.protocol_name}`}
                  >
                    <ArrowRight className="h-4 w-4" />
                  </Link>
                </div>
              </li>
            ))}
          </ul>
        </HelpCard>

        <HelpCard
          title="Latest Alerts"
          helpText="Real-time alerts triggered by Health Factor drops, oracle deviations, or composite score spikes."
          isLoading={alertsQ.isLoading}
          error={alertsQ.error}
          onRetry={() => void alertsQ.refetch()}
          isEmpty={!alertsQ.isLoading && (alertsQ.data?.alerts.length ?? 0) === 0}
          emptyMessage="No alerts right now, which is good news."
          action={
            <Link to="/alerts" className="text-xs font-semibold text-indigo-600 hover:underline">
              View all
            </Link>
          }
        >
          <ul className="space-y-2.5">
            {alertsQ.data?.alerts.map((a) => (
              <li key={a.id} className="rounded-lg border border-slate-100 p-3 text-sm dark:border-slate-800">
                <div className="flex items-center justify-between gap-2">
                  <StatusBadge status={a.severity === "critical" ? "Critical" : a.severity === "warning" ? "Watch" : "Safe"} />
                  <span className="text-xs text-slate-400">{new Date(a.created_at).toLocaleTimeString()}</span>
                </div>
                <p className="mt-1.5 text-slate-700 dark:text-slate-300">{a.message}</p>
              </li>
            ))}
          </ul>
        </HelpCard>
      </div>

      {/* Explainability Modal: Why is this score X? */}
      {explainRow && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" role="dialog" aria-modal="true">
          <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl dark:border-slate-800 dark:bg-slate-900">
            <div className="flex items-center justify-between">
              <h3 className="text-lg font-bold">
                Why is {explainRow.protocol_name} scored {explainRow.composite_score.toFixed(1)}?
              </h3>
              <button
                type="button"
                onClick={() => setExplainRow(null)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
                aria-label="Close explanation"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <p className="mt-1 text-sm text-slate-500">
              Every composite score combines <Term id="oracle" />, <Term id="utilization" />, <Term id="whale" /> concentration, cascade risk, and near-<Term id="liquidation" /> loans:
            </p>
            <div className="mt-4 space-y-3">
              {explainQ.isLoading ? (
                <div className="h-32 animate-pulse rounded bg-slate-100 dark:bg-slate-800" />
              ) : (
                explainQ.data?.score_breakdown?.components?.map((c) => (
                  <div key={c.name} className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                    <div className="flex items-center justify-between text-sm font-semibold">
                      <span>
                        {c.label} ({c.weight_pct.toFixed(0)}% weight)
                      </span>
                      <span className="tabular-nums text-indigo-600 dark:text-indigo-400">
                        +{c.contribution.toFixed(1)} pts (raw {c.raw_score.toFixed(0)}/100)
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">{c.explanation}</p>
                  </div>
                ))
              )}
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <Link
                to={`/protocols/${explainRow.protocol_id}`}
                onClick={() => setExplainRow(null)}
                className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700"
              >
                Open Protocol Detail
              </Link>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

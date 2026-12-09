import { useQuery } from "@tanstack/react-query";
import { Activity, Cpu, Database, Radio } from "lucide-react";
import { HelpCard } from "../components/HelpCard";
import { StatusBadge } from "../components/StatusBadge";
import { useDataMode } from "../hooks/useDataMode";
import { apiFetch } from "../lib/api";

interface LiveStatusResp {
  as_of: string;
  data_mode: string;
  latest_block: number;
  indexed_block: number;
  block_lag: number;
  coverage_note: string;
  rpc: {
    activeProvider: string;
    activeUrlRedacted: string;
    rpsCurrent: number;
    rpsLimit: number;
    effectiveBlockRange: number;
    rateLimit429Count1h: number;
  };
  bootstrap: {
    status: string;
    progressPct: number;
    discoveredWallets: number;
    lookbackDays: number;
  };
  oracle_feeds: Array<{
    symbol: string;
    staleness_seconds: number;
    heartbeat_seconds: number;
    severity: number;
  }>;
}

export function StatusPage() {
  const { dataMode } = useDataMode();
  const q = useQuery({
    queryKey: ["live-status", dataMode],
    queryFn: () => apiFetch<LiveStatusResp>("/v1/status", { dataMode }),
    refetchInterval: 5000,
  });

  const d = q.data;

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <HelpCard title="Active RPC Provider" isLoading={q.isLoading} error={q.error} onRetry={() => void q.refetch()}>
          <div className="flex items-center gap-2 text-lg font-bold capitalize">
            <Radio className="h-5 w-5 text-indigo-600" />
            {d?.rpc.activeProvider ?? "—"}
          </div>
          <p className="mt-1 truncate font-mono text-xs text-slate-500">{d?.rpc.activeUrlRedacted}</p>
        </HelpCard>

        <HelpCard title="Block Lag" isLoading={q.isLoading}>
          <div className="flex items-center gap-2 text-lg font-bold tabular-nums">
            <Cpu className="h-5 w-5 text-indigo-600" />
            {d ? `${d.block_lag} blocks behind` : "—"}
          </div>
          <p className="mt-1 text-xs text-slate-500">
            {d?.latest_block ? `Head #${d.latest_block.toLocaleString()} • Indexed #${d.indexed_block.toLocaleString()}` : "Demo mode"}
          </p>
        </HelpCard>

        <HelpCard title="RPC Rate & 429s (1h)" isLoading={q.isLoading}>
          <div className="flex items-center gap-2 text-lg font-bold tabular-nums">
            <Activity className="h-5 w-5 text-indigo-600" />
            {d ? `${d.rpc.rpsCurrent} / ${d.rpc.rpsLimit} req/s` : "—"}
          </div>
          <p className="mt-1 text-xs text-slate-500">
            429s (last 1h): <strong>{d?.rpc.rateLimit429Count1h ?? 0}</strong> • getLogs range: {d?.rpc.effectiveBlockRange ?? 0}
          </p>
        </HelpCard>

        <HelpCard title="Bootstrap Progress" isLoading={q.isLoading}>
          <div className="flex items-center gap-2 text-lg font-bold tabular-nums">
            <Database className="h-5 w-5 text-indigo-600" />
            {d ? `${d.bootstrap.progressPct}%` : "—"}
          </div>
          <div className="mt-2 h-2 w-full rounded-full bg-slate-200 dark:bg-slate-800">
            <div
              className="h-2 rounded-full bg-indigo-600 transition-all"
              style={{ width: `${d?.bootstrap.progressPct ?? 0}%` }}
            />
          </div>
          <p className="mt-1 text-xs text-slate-500">{d?.coverage_note}</p>
        </HelpCard>
      </div>

      <HelpCard
        title="Oracle Feed Freshness"
        isLoading={q.isLoading}
        isEmpty={!q.isLoading && (d?.oracle_feeds.length ?? 0) === 0}
        emptyMessage="No oracle feeds reported yet."
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase text-slate-500 dark:border-slate-800">
              <tr>
                <th className="py-2 pr-4">Asset</th>
                <th className="py-2 pr-4">Staleness</th>
                <th className="py-2 pr-4">Heartbeat</th>
                <th className="py-2">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {(d?.oracle_feeds ?? []).map((o) => (
                <tr key={o.symbol}>
                  <td className="py-2 pr-4 font-semibold">{o.symbol}</td>
                  <td className="py-2 pr-4 tabular-nums">{Math.round(o.staleness_seconds)}s</td>
                  <td className="py-2 pr-4 tabular-nums">{o.heartbeat_seconds}s</td>
                  <td className="py-2">
                    <StatusBadge status={o.severity >= 45 ? "Danger" : o.severity >= 20 ? "Watch" : "Safe"} showDot />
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

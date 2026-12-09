import { useQuery } from "@tanstack/react-query";
import { HelpCard } from "../components/HelpCard";
import { PlainEnglishCard } from "../components/PlainEnglishCard";
import { StatusBadge } from "../components/StatusBadge";
import { Term } from "../components/Term";
import { useDataMode } from "../hooks/useDataMode";
import { useUserMode } from "../hooks/useUserMode";
import { apiFetch, formatUsd } from "../lib/api";
import { narrateOracles } from "../lib/narrative";

interface OracleFeed {
  chain_id: number;
  feed_id: string;
  symbol: string;
  heartbeat_seconds: number;
  spot_price: number;
  twap_price: number;
  dex_price: number;
  dex_depth_usd: number;
  staleness_seconds: number;
  deviation_pct: number;
  l2_sequencer_up: boolean;
  severity: number;
  manipulation_suspected: boolean;
}

export function OracleMonitorPage() {
  const { dataMode } = useDataMode();
  const { isAdvanced } = useUserMode();
  const q = useQuery({
    queryKey: ["oracles", dataMode],
    queryFn: () => apiFetch<{ data_freshness_seconds?: number; feeds: OracleFeed[] }>("/v1/oracles/deviations", { dataMode }),
    refetchInterval: 5000,
  });

  const feeds = q.data?.feeds ?? [];
  const narrative = narrateOracles(feeds);

  return (
    <div className="space-y-6">
      <PlainEnglishCard
        status={narrative.status}
        summary={narrative.summary}
        freshnessSeconds={q.data?.data_freshness_seconds}
      />
      <HelpCard
        title={<span><Term id="oracle" /> Health & Manipulation Monitor</span>}
        helpText="Tracks price feed staleness against heartbeat, spot vs. TWAP/DEX spread, and L2 sequencer uptime."
        freshnessSeconds={q.data?.data_freshness_seconds}
        isLoading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        isEmpty={!q.isLoading && feeds.length === 0}
        emptyMessage="No oracle feeds reporting right now."
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs uppercase text-slate-500 dark:border-slate-800">
              <tr>
                <th className="py-2 pr-4">Feed</th>
                <th className="py-2 pr-4">Spot / DEX</th>
                {isAdvanced && <th className="py-2 pr-4"><Term id="twap" /></th>}
                <th className="py-2 pr-4">Age vs Heartbeat</th>
                <th className="py-2 pr-4">Spread</th>
                {isAdvanced && <th className="py-2 pr-4">DEX Depth (<Term id="slippage" />)</th>}
                <th className="py-2">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {feeds.map((f) => {
                const agePct = Math.min(100, (f.staleness_seconds / f.heartbeat_seconds) * 100);
                const status = f.severity >= 75 ? "Critical" : f.severity >= 45 ? "Danger" : f.severity >= 20 ? "Watch" : "Safe";
                return (
                  <tr key={`${f.chain_id}-${f.feed_id}`}>
                    <td className="py-3 pr-4 font-semibold">
                      {f.symbol}
                      {f.manipulation_suspected && (
                        <span className="ml-2 rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-bold text-rose-700">
                          MANIPULATION RISK
                        </span>
                      )}
                    </td>
                    <td className="py-3 pr-4 tabular-nums">
                      ${f.spot_price.toLocaleString()} / ${f.dex_price.toLocaleString()}
                    </td>
                    {isAdvanced && <td className="py-3 pr-4 tabular-nums">${f.twap_price.toLocaleString()}</td>}
                    <td className="py-3 pr-4">
                      <div className="w-32">
                        <div className="mb-1 flex justify-between text-xs text-slate-500">
                          <span>{Math.round(f.staleness_seconds)}s</span>
                          <span>{f.heartbeat_seconds}s</span>
                        </div>
                        <div className="h-2 w-full rounded-full bg-slate-200 dark:bg-slate-800">
                          <div
                            className={`h-2 rounded-full ${agePct > 90 ? "bg-rose-500" : agePct > 60 ? "bg-amber-500" : "bg-emerald-500"}`}
                            style={{ width: `${agePct}%` }}
                          />
                        </div>
                      </div>
                    </td>
                    <td className="py-3 pr-4 tabular-nums">{f.deviation_pct.toFixed(2)}%</td>
                    {isAdvanced && <td className="py-3 pr-4 tabular-nums">{formatUsd(f.dex_depth_usd)}</td>}
                    <td className="py-3">
                      <StatusBadge status={status} showDot />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </HelpCard>
    </div>
  );
}

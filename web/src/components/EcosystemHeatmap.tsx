import { useNavigate } from "react-router-dom";
import { formatUsd } from "../lib/api";
import { StatusBadge } from "./StatusBadge";

export interface HeatmapCellData {
  metric: string;
  label: string;
  score: number;
  status: string;
  tooltip: string;
}

export interface HeatmapRowData {
  chain_id: number;
  protocol_id: string;
  protocol_name: string;
  market_id: string;
  composite_score: number;
  status: string;
  total_collateral_usd: number;
  total_debt_usd: number;
  cells: HeatmapCellData[];
}

const CELL_BG: Record<string, string> = {
  Safe: "bg-emerald-50 hover:bg-emerald-100 border-emerald-200 text-emerald-900 dark:bg-emerald-950/40 dark:border-emerald-800 dark:text-emerald-200",
  Watch: "bg-amber-50 hover:bg-amber-100 border-amber-200 text-amber-900 dark:bg-amber-950/40 dark:border-amber-800 dark:text-amber-200",
  Danger: "bg-orange-50 hover:bg-orange-100 border-orange-200 text-orange-900 dark:bg-orange-950/40 dark:border-orange-800 dark:text-orange-200",
  Critical: "bg-rose-50 hover:bg-rose-100 border-rose-200 text-rose-900 dark:bg-rose-950/40 dark:border-rose-800 dark:text-rose-200",
};

export function EcosystemHeatmap({
  rows,
  onSelectScore,
}: {
  rows: HeatmapRowData[];
  onSelectScore?: (row: HeatmapRowData) => void;
}) {
  const navigate = useNavigate();

  if (rows.length === 0) {
    return (
      <div className="rounded-lg border border-dashed border-slate-300 p-8 text-center text-sm text-slate-500 dark:border-slate-700">
        No protocol metrics available yet. Waiting for initial sync...
      </div>
    );
  }

  const columns = rows[0]?.cells.map((c) => c.label) ?? ["Oracle", "Liquidity", "Concentration", "Cascade", "Near-Liq"];

  return (
    <div className="overflow-x-auto" role="region" aria-label="Ecosystem Risk Heatmap">
      <div className="min-w-[720px] grid gap-2" style={{ gridTemplateColumns: "1.6fr repeat(5, 1fr) 1.1fr" }}>
        {/* Header */}
        <div className="px-3 py-2 text-xs font-semibold uppercase tracking-wider text-slate-500">Protocol</div>
        {columns.map((col) => (
          <div key={col} className="px-2 py-2 text-center text-xs font-semibold uppercase tracking-wider text-slate-500">
            {col}
          </div>
        ))}
        <div className="px-3 py-2 text-right text-xs font-semibold uppercase tracking-wider text-slate-500">Composite</div>

        {/* Rows */}
        {rows.map((row) => (
          <div key={`${row.protocol_id}-${row.market_id}`} className="contents">
            <button
              type="button"
              onClick={() => navigate(`/protocols/${row.protocol_id}`)}
              className="flex flex-col justify-center rounded-lg border border-slate-200 bg-slate-50/70 px-3 py-2.5 text-left transition hover:bg-slate-100 dark:border-slate-800 dark:bg-slate-800/40 dark:hover:bg-slate-800"
            >
              <span className="font-semibold text-slate-900 dark:text-slate-100">{row.protocol_name}</span>
              <span className="text-xs text-slate-500">
                Col {formatUsd(row.total_collateral_usd)} • Debt {formatUsd(row.total_debt_usd)}
              </span>
            </button>

            {row.cells.map((cell) => (
              <button
                key={cell.metric}
                type="button"
                title={cell.tooltip}
                onClick={() => (onSelectScore ? onSelectScore(row) : navigate(`/protocols/${row.protocol_id}`))}
                className={`flex flex-col items-center justify-center rounded-lg border px-2 py-2.5 transition focus:outline-none focus:ring-2 focus:ring-indigo-500 ${
                  CELL_BG[cell.status] ?? CELL_BG.Watch
                }`}
              >
                <span className="text-lg font-bold tabular-nums">{cell.score.toFixed(0)}</span>
                <span className="text-[11px] font-medium">{cell.status}</span>
              </button>
            ))}

            <button
              type="button"
              onClick={() => (onSelectScore ? onSelectScore(row) : navigate(`/protocols/${row.protocol_id}`))}
              className="flex flex-col items-end justify-center rounded-lg border border-slate-200 bg-white px-3 py-2.5 transition hover:bg-slate-50 dark:border-slate-800 dark:bg-slate-900 dark:hover:bg-slate-800"
              title="Click to see why this score was calculated"
            >
              <span className="text-lg font-bold tabular-nums text-slate-900 dark:text-slate-100">
                {row.composite_score.toFixed(1)}
              </span>
              <StatusBadge status={row.status} showDot />
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}

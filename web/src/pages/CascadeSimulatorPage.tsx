import { useQueryClient } from "@tanstack/react-query";
import { Download, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Legend, Tooltip, XAxis, YAxis } from "recharts";
import { HelpCard } from "../components/HelpCard";
import { PlainEnglishCard } from "../components/PlainEnglishCard";
import { ShareExportBar } from "../components/ShareExportBar";
import { Term } from "../components/Term";
import { apiFetch, formatUsd } from "../lib/api";
import { narrateSimulator } from "../lib/narrative";

interface CascadeResultData {
  total_liquidated_positions: number;
  total_liquidated_usd: number;
  total_bad_debt_usd: number;
  protocol_insolvency_flag: boolean;
  summary_text: string;
  rounds: Array<{
    round_num: number;
    newly_liquidated_count: number;
    liquidated_debt_usd: number;
    bad_debt_usd: number;
    max_price_drop_pct: number;
    asset_prices?: Record<string, number>;
  }>;
}

const PRESETS = [
  { id: "drop_10", label: "-10% Drop", shocks: { ETH: -0.1, WBTC: -0.1, wstETH: -0.1, CRV: -0.12 } },
  { id: "drop_20", label: "-20% Drop", shocks: { ETH: -0.2, WBTC: -0.2, wstETH: -0.21, CRV: -0.25 } },
  { id: "drop_30", label: "-30% Drop", shocks: { ETH: -0.3, WBTC: -0.3, wstETH: -0.32, CRV: -0.38 } },
  { id: "drop_50", label: "-50% Crash", shocks: { ETH: -0.5, WBTC: -0.48, wstETH: -0.52, CRV: -0.6 } },
  { id: "black_thursday_2020", label: "Black Thursday 2020", shocks: { ETH: -0.45, WBTC: -0.4, wstETH: -0.45, CRV: -0.5 } },
  { id: "nov_2022_crv", label: "Nov 2022 CRV", shocks: { ETH: -0.15, WBTC: -0.12, wstETH: -0.16, CRV: -0.55 } },
  { id: "aug_2024_drop", label: "Aug 2024 Drop", shocks: { ETH: -0.24, WBTC: -0.18, wstETH: -0.25, CRV: -0.3 } },
];

function CascadeChart({
  result,
  shocks,
}: {
  result: CascadeResultData;
  shocks: Record<string, number>;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [chartWidth, setChartWidth] = useState(480);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const measure = () => {
      const w = Math.floor(el.getBoundingClientRect().width);
      if (w > 120) setChartWidth(w);
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const hasLiquidations = result.total_liquidated_usd > 0;
  const fallbackData = Object.entries(shocks).map(([asset, pct]) => ({
    asset,
    shock_pct: Math.abs(pct),
  }));

  return (
    <div ref={containerRef} className="mt-4 w-full overflow-hidden" style={{ height: 260 }}>
      {hasLiquidations ? (
        <BarChart width={chartWidth} height={260} data={result.rounds}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
          <XAxis
            dataKey="round_num"
            label={{ value: "Cascade Round", position: "insideBottom", offset: -4 }}
            fontSize={11}
          />
          <YAxis tickFormatter={(v) => formatUsd(Number(v))} fontSize={11} />
          <Tooltip formatter={(v) => formatUsd(Number(v))} />
          <Legend />
          <Bar dataKey="liquidated_debt_usd" name="Liquidated Debt ($)" fill="#4f46e5" isAnimationActive={false} />
          <Bar dataKey="bad_debt_usd" name="Bad Debt ($)" fill="#e11d48" isAnimationActive={false} />
        </BarChart>
      ) : (
        <BarChart width={chartWidth} height={260} data={fallbackData}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
          <XAxis dataKey="asset" fontSize={11} />
          <YAxis unit="%" fontSize={11} />
          <Tooltip formatter={(v) => `-${v}%`} />
          <Legend />
          <Bar dataKey="shock_pct" name="Applied Price Drop (%)" fill="#6366f1" isAnimationActive={false} />
        </BarChart>
      )}
    </div>
  );
}

export function CascadeSimulatorPage() {
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const chartRef = useRef<HTMLDivElement>(null);
  const [shocks, setShocksState] = useState<Record<string, number>>(() => ({
    ETH: Number(searchParams.get("ETH") ?? -20),
    WBTC: Number(searchParams.get("WBTC") ?? -20),
    wstETH: Number(searchParams.get("wstETH") ?? -21),
    CRV: Number(searchParams.get("CRV") ?? -25),
  }));

  const setShocks = (updater: Record<string, number> | ((prev: Record<string, number>) => Record<string, number>)) => {
    setShocksState((prev) => {
      const next = typeof updater === "function" ? updater(prev) : updater;
      const params = new URLSearchParams();
      for (const [k, v] of Object.entries(next)) params.set(k, String(v));
      setSearchParams(params, { replace: true });
      return next;
    });
  };
  const [running, setRunning] = useState(false);
  const [resultA, setResultA] = useState<CascadeResultData | null>(null);
  const [resultB, setResultB] = useState<CascadeResultData | null>(null);
  const [error, setError] = useState<string | null>(null);

  const runSimulation = async (target: "A" | "B") => {
    setRunning(true);
    setError(null);
    try {
      const payload = {
        shocks_pct: Object.fromEntries(Object.entries(shocks).map(([k, v]) => [k, v / 100])),
      };
      const start = await apiFetch<{ job_id: string; status: string; result: CascadeResultData | null }>(
        "/v1/simulations/cascade",
        { method: "POST", body: JSON.stringify(payload) },
      );

      let finalRes = start.result;
      if (!finalRes && start.status !== "completed") {
        for (let i = 0; i < 50; i++) {
          await new Promise((r) => setTimeout(r, 400));
          const poll = await apiFetch<{ status: string; result: CascadeResultData | null }>(
            `/v1/simulations/cascade/${start.job_id}`,
          );
          if (poll.status === "completed" && poll.result) {
            finalRes = poll.result;
            break;
          }
          if (poll.status === "failed") throw new Error("Simulation failed");
        }
      }
      if (finalRes) {
        if (target === "A") setResultA(finalRes);
        else setResultB(finalRes);
      } else {
        setError("Simulation timed out before completing. Click Run Scenario A to retry.");
      }
    } catch (e) {
      setError(String(e));
    } finally {
      setRunning(false);
    }
  };

  useEffect(() => {
    void runSimulation("A");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const downloadReport = () => {
    if (!resultA) return;
    const blob = new Blob([JSON.stringify({ scenarioA: resultA, scenarioB: resultB }, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "cascade-simulation-report.json";
    a.click();
    URL.revokeObjectURL(url);
  };

  const narrative = narrateSimulator(resultA);

  return (
    <div className="space-y-6">
      <PlainEnglishCard status={narrative.status} summary={narrative.summary} />

      <HelpCard
        title={<span><Term id="liquidation" /> Cascade Simulator</span>}
        helpText="Adjust price drop sliders or pick a historical crash preset. The simulator models iterative liquidations selling collateral into DEX liquidity pools (slippage)."
      >
        <div className="mb-4 flex flex-wrap gap-2">
          {PRESETS.map((p) => {
            const isActive = Object.entries(p.shocks).every(
              ([k, v]) => shocks[k] === Math.round(v * 100),
            );
            return (
              <button
                key={p.id}
                type="button"
                onClick={() =>
                  setShocks(Object.fromEntries(Object.entries(p.shocks).map(([k, v]) => [k, Math.round(v * 100)])))
                }
                className={`rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors duration-150 ${
                  isActive
                    ? "border-indigo-600 bg-indigo-50 text-indigo-700 dark:border-indigo-500 dark:bg-indigo-950/60 dark:text-indigo-300"
                    : "border-slate-200 hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
                }`}
              >
                {p.label}
              </button>
            );
          })}
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {Object.entries(shocks).map(([asset, pct]) => (
            <label
              key={asset}
              className="block rounded-lg border border-slate-200 p-3 transition-colors hover:border-slate-300 dark:border-slate-800 dark:hover:border-slate-700"
            >
              <div className="flex justify-between text-sm font-semibold">
                <span>{asset} Shock</span>
                <span className="tabular-nums text-rose-600">{pct}%</span>
              </div>
              <input
                type="range"
                min={-70}
                max={0}
                value={pct}
                onChange={(e) => setShocks((s) => ({ ...s, [asset]: Number(e.target.value) }))}
                className="mt-2 w-full accent-indigo-600"
              />
            </label>
          ))}
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-3">
          <button
            type="button"
            disabled={running}
            onClick={() => void runSimulation("A")}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            <Play className="h-4 w-4" /> {running ? "Simulating..." : "Run Scenario A"}
          </button>
          <button
            type="button"
            disabled={running}
            onClick={() => void runSimulation("B")}
            className="rounded-lg border border-indigo-600 px-4 py-2.5 text-sm font-semibold text-indigo-600 hover:bg-indigo-50 dark:text-indigo-400 dark:hover:bg-indigo-950/40"
          >
            Save as Comparison (B)
          </button>
          {resultA && (
            <button
              type="button"
              onClick={downloadReport}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-2 text-sm font-medium dark:border-slate-700"
            >
              <Download className="h-4 w-4" /> Download Report
            </button>
          )}
        </div>
        {error && <p className="mt-3 text-sm text-rose-600">{error}</p>}
      </HelpCard>

      {!resultA && running && (
        <HelpCard title="Scenario A Summary" isLoading>
          <div />
        </HelpCard>
      )}

      {resultA && (
        <div className="grid gap-6 lg:grid-cols-2" ref={chartRef}>
          <HelpCard
            className="min-w-0"
            title="Scenario A Summary"
            action={<ShareExportBar chartRef={chartRef} filename="cascade-simulation.png" />}
          >
            <p className="text-base font-medium text-slate-900 dark:text-slate-100">{resultA.summary_text}</p>
            <div className="mt-4 grid grid-cols-3 gap-3 text-center">
              <div className="rounded-lg bg-slate-50 p-3 dark:bg-slate-800/60">
                <div className="text-xs text-slate-500">Liquidated</div>
                <div className="text-lg font-bold">{formatUsd(resultA.total_liquidated_usd)}</div>
              </div>
              <div className="rounded-lg bg-slate-50 p-3 dark:bg-slate-800/60">
                <div className="text-xs text-slate-500"><Term id="bad-debt" /></div>
                <div className="text-lg font-bold text-rose-600">{formatUsd(resultA.total_bad_debt_usd)}</div>
              </div>
              <div className="rounded-lg bg-slate-50 p-3 dark:bg-slate-800/60">
                <div className="text-xs text-slate-500">Positions</div>
                <div className="text-lg font-bold">{resultA.total_liquidated_positions}</div>
              </div>
            </div>
            <CascadeChart result={resultA} shocks={shocks} />
            {resultA.total_liquidated_positions === 0 && (
              <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
                0 liquidations triggered on the current active positions at this shock level. Try a deeper crash preset or switch to{" "}
                <button
                  type="button"
                  onClick={async () => {
                    await apiFetch("/v1/settings/mode", { method: "POST", body: JSON.stringify({ mode: "demo" }) });
                    await queryClient.invalidateQueries();
                    void runSimulation("A");
                  }}
                  className="font-bold underline"
                >
                  Demo Mode (2,000 positions)
                </button>{" "}
                to see multi-round cascade waves.
              </div>
            )}
          </HelpCard>

          {resultB ? (
            <HelpCard className="min-w-0" title="Scenario B (Side-by-Side Comparison)">
              <p className="text-base font-medium text-slate-900 dark:text-slate-100">{resultB.summary_text}</p>
              <div className="mt-4 grid grid-cols-3 gap-3 text-center">
                <div className="rounded-lg bg-slate-50 p-3 dark:bg-slate-800/60">
                  <div className="text-xs text-slate-500">Liquidated</div>
                  <div className="text-lg font-bold">{formatUsd(resultB.total_liquidated_usd)}</div>
                </div>
                <div className="rounded-lg bg-slate-50 p-3 dark:bg-slate-800/60">
                  <div className="text-xs text-slate-500">Bad Debt</div>
                  <div className="text-lg font-bold text-rose-600">{formatUsd(resultB.total_bad_debt_usd)}</div>
                </div>
                <div className="rounded-lg bg-slate-50 p-3 dark:bg-slate-800/60">
                  <div className="text-xs text-slate-500">Positions</div>
                  <div className="text-lg font-bold">{resultB.total_liquidated_positions}</div>
                </div>
              </div>
              <CascadeChart result={resultB} shocks={shocks} />
            </HelpCard>
          ) : (
            <HelpCard className="min-w-0" title="Side-by-Side Comparison">
              <p className="text-sm text-slate-500">
                Adjust the sliders and click <strong>Save as Comparison (B)</strong> to compare two crash scenarios side-by-side.
              </p>
            </HelpCard>
          )}
        </div>
      )}
    </div>
  );
}

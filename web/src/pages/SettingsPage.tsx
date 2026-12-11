import { useQuery, useQueryClient } from "@tanstack/react-query";
import { RotateCcw, Zap } from "lucide-react";
import { useState } from "react";
import { HelpCard } from "../components/HelpCard";
import { NotificationsWizard } from "../components/NotificationsWizard";
import { useDataMode } from "../hooks/useDataMode";
import { apiFetch, getApiKey, setApiKey } from "../lib/api";

interface SettingsResp {
  data_mode: string;
  default_mode?: string;
  hf_tiers: Record<string, number>;
  weights: Record<string, number>;
  channels_configured: Record<string, boolean>;
}

export function SettingsPage() {
  const qc = useQueryClient();
  const { dataMode, setDataMode, modeStatus, isLiveAvailable, liveUnavailableReason } = useDataMode();
  const [keyInput, setKeyInput] = useState(getApiKey());
  const [crashMsg, setCrashMsg] = useState<string | null>(null);
  const [resetMsg, setResetMsg] = useState<string | null>(null);
  const [scenario, setScenario] = useState("instant_crash");

  const q = useQuery({
    queryKey: ["settings", dataMode],
    queryFn: () => apiFetch<SettingsResp>("/v1/settings", { dataMode }),
  });

  const triggerCrash = async () => {
    setCrashMsg(null);
    await apiFetch("/v1/demo/crash", {
      method: "POST",
      dataMode: "demo",
      body: JSON.stringify({ scenario }),
    });
    await qc.invalidateQueries();
    setCrashMsg("Market crash triggered! Watch Alerts & Heatmap update within 3 seconds.");
  };

  const resetDemo = async () => {
    setResetMsg(null);
    await apiFetch("/v1/demo/reset", { method: "POST", dataMode: "demo" });
    await qc.invalidateQueries();
    setResetMsg("Demo dataset restored to initial state.");
  };

  return (
    <div className="space-y-6">
      <div className="grid gap-6 lg:grid-cols-2">
      <HelpCard
        title="Demo Mode Crash Simulator"
        helpText="Injects a synthetic market crash or replays a recorded historical stress event so you can see alerts and cascade risk light up immediately."
      >
        <div className="space-y-3">
          <label className="block text-sm font-medium">Scenario to Replay</label>
          <select
            value={scenario}
            onChange={(e) => setScenario(e.target.value)}
            className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
          >
            <option value="instant_crash">Instant Flash Crash (-28% ETH, -35% CRV)</option>
            <option value="black_thursday_2020">Black Thursday (March 2020)</option>
            <option value="nov_2022_crv">CRV Liquidity Event (Nov 2022)</option>
            <option value="aug_2024_drop">August 2024 Market Drop</option>
          </select>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => void triggerCrash()}
              className="inline-flex items-center gap-2 rounded-lg bg-rose-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-rose-700"
            >
              <Zap className="h-4 w-4" /> Simulate a market crash
            </button>
            <button
              type="button"
              onClick={() => void resetDemo()}
              className="inline-flex items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 px-4 py-2.5 text-sm font-semibold text-amber-800 hover:bg-amber-100 dark:border-amber-800 dark:bg-amber-950/60 dark:text-amber-200"
            >
              <RotateCcw className="h-4 w-4" /> Reset demo data
            </button>
          </div>
          {crashMsg && <p className="text-sm font-medium text-emerald-600">{crashMsg}</p>}
          {resetMsg && <p className="text-sm font-medium text-amber-600">{resetMsg}</p>}
        </div>
      </HelpCard>

      <HelpCard title="API Key & System Configuration" helpText="Configured via environment variables. Save your local API key here.">
        <div className="space-y-4 text-sm">
          <div>
            <label className="block font-medium mb-1">Active API Key</label>
            <div className="flex gap-2">
              <input
                type="password"
                value={keyInput}
                onChange={(e) => setKeyInput(e.target.value)}
                className="flex-1 rounded-lg border border-slate-200 px-3 py-1.5 dark:border-slate-700 dark:bg-slate-800"
              />
              <button
                type="button"
                onClick={() => setApiKey(keyInput)}
                className="rounded-lg bg-indigo-600 px-4 py-1.5 font-semibold text-white"
              >
                Save
              </button>
            </div>
          </div>

          {q.data && (
            <div className="space-y-3 rounded-lg bg-slate-50 p-3 dark:bg-slate-800/60">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div>
                    Active View: <strong className="uppercase">{dataMode}</strong>
                  </div>
                  <div className="text-xs text-slate-500">
                    Server Default: <strong className="uppercase">{q.data.default_mode ?? "live"}</strong>
                  </div>
                </div>
                <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 dark:border-slate-700 dark:bg-slate-900">
                  <button
                    type="button"
                    onClick={() => setDataMode("demo")}
                    className={`rounded-md px-3 py-1 text-xs font-semibold transition ${
                      dataMode === "demo"
                        ? "bg-amber-500 text-white"
                        : "text-slate-600 hover:bg-slate-100 dark:text-slate-300"
                    }`}
                  >
                    Demo Mode
                  </button>
                  <button
                    type="button"
                    disabled={!isLiveAvailable}
                    title={liveUnavailableReason ?? "Switch to Live"}
                    onClick={() => setDataMode("live")}
                    className={`rounded-md px-3 py-1 text-xs font-semibold transition disabled:opacity-50 ${
                      dataMode === "live"
                        ? "bg-emerald-600 text-white"
                        : "text-slate-600 hover:bg-slate-100 dark:text-slate-300"
                    }`}
                  >
                    Live Mode
                  </button>
                </div>
              </div>
              {modeStatus && (
                <div className="grid gap-2 sm:grid-cols-2">
                  <div className="rounded-lg border border-slate-200 bg-white p-2.5 text-xs dark:border-slate-700 dark:bg-slate-900">
                    <div className="font-semibold text-emerald-700 dark:text-emerald-300">
                      Live Mode: {modeStatus.live.available ? "Available" : "Unavailable"}
                    </div>
                    <div className="mt-0.5 text-slate-500">
                      {modeStatus.live.reason ?? `Block #${modeStatus.live.latest_block?.toLocaleString() ?? 0} • ${modeStatus.live.position_count} positions`}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-white p-2.5 text-xs dark:border-slate-700 dark:bg-slate-900">
                    <div className="font-semibold text-amber-700 dark:text-amber-300">
                      Demo Mode: {modeStatus.demo.available ? "Ready" : "Not seeded"}
                    </div>
                    <div className="mt-0.5 text-slate-500">
                      {modeStatus.demo.position_count.toLocaleString()} synthetic positions
                    </div>
                  </div>
                </div>
              )}
              <div>
                Composite Weights: Oracle {q.data.weights.oracle}% • Liquidity {q.data.weights.liquidity}% • Conc{" "}
                {q.data.weights.concentration}% • Cascade {q.data.weights.cascade}% • Near-Liq{" "}
                {q.data.weights.near_liquidation}%
              </div>
              <div>
                HF Tiers: Safe &ge;{q.data.hf_tiers.safe} • Watch &ge;{q.data.hf_tiers.watch} • Danger &ge;
                {q.data.hf_tiers.danger}
              </div>
            </div>
          )}
        </div>
      </HelpCard>
      </div>

      <NotificationsWizard />
    </div>
  );
}

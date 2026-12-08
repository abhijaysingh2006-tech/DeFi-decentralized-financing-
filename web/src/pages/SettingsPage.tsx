import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Zap } from "lucide-react";
import { useState } from "react";
import { HelpCard } from "../components/HelpCard";
import { apiFetch, getApiKey, setApiKey } from "../lib/api";

interface SettingsResp {
  data_mode: string;
  hf_tiers: Record<string, number>;
  weights: Record<string, number>;
  channels_configured: Record<string, boolean>;
}

export function SettingsPage() {
  const qc = useQueryClient();
  const [keyInput, setKeyInput] = useState(getApiKey());
  const [crashMsg, setCrashMsg] = useState<string | null>(null);
  const [modeMsg, setModeMsg] = useState<string | null>(null);
  const [switching, setSwitching] = useState(false);
  const [scenario, setScenario] = useState("instant_crash");

  const q = useQuery({
    queryKey: ["settings"],
    queryFn: () => apiFetch<SettingsResp>("/v1/settings"),
  });

  const triggerCrash = async () => {
    setCrashMsg(null);
    await apiFetch("/v1/demo/crash", {
      method: "POST",
      body: JSON.stringify({ scenario }),
    });
    setCrashMsg("Market crash triggered! Watch Alerts & Heatmap update within 3 seconds.");
  };

  const confirmModeReload = async (target: "demo" | "live") => {
    if (!window.confirm(`Switch active dataset to ${target.toUpperCase()} mode?`)) {
      return;
    }
    setSwitching(true);
    setModeMsg(null);
    try {
      await apiFetch("/v1/settings/mode", {
        method: "POST",
        body: JSON.stringify({ mode: target }),
      });
      await qc.invalidateQueries();
      setModeMsg(`Switched to ${target.toUpperCase()} mode.`);
    } catch (e) {
      setModeMsg(`Failed to switch mode: ${String(e)}`);
    } finally {
      setSwitching(false);
    }
  };

  return (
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
          <button
            type="button"
            onClick={() => void triggerCrash()}
            className="inline-flex items-center gap-2 rounded-lg bg-rose-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-rose-700"
          >
            <Zap className="h-4 w-4" /> Simulate a market crash
          </button>
          {crashMsg && <p className="text-sm font-medium text-emerald-600">{crashMsg}</p>}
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
            <div className="space-y-2 rounded-lg bg-slate-50 p-3 dark:bg-slate-800/60">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span>
                  Data Mode: <strong className="uppercase">{q.data.data_mode}</strong>
                </span>
                <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5 dark:border-slate-700 dark:bg-slate-900">
                  <button
                    type="button"
                    disabled={switching || q.data.data_mode === "demo"}
                    onClick={() => void confirmModeReload("demo")}
                    className={`rounded-md px-3 py-1 text-xs font-semibold transition ${
                      q.data.data_mode === "demo"
                        ? "bg-amber-500 text-white"
                        : "text-slate-600 hover:bg-slate-100 dark:text-slate-300"
                    }`}
                  >
                    Demo Mode
                  </button>
                  <button
                    type="button"
                    disabled={switching || q.data.data_mode === "live"}
                    onClick={() => void confirmModeReload("live")}
                    className={`rounded-md px-3 py-1 text-xs font-semibold transition ${
                      q.data.data_mode === "live"
                        ? "bg-emerald-600 text-white"
                        : "text-slate-600 hover:bg-slate-100 dark:text-slate-300"
                    }`}
                  >
                    Live Mode
                  </button>
                </div>
              </div>
              {modeMsg && <p className="text-xs font-medium text-indigo-600">{modeMsg}</p>}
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
  );
}

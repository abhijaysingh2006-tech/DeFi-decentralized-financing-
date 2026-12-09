import { ArrowRight, Sparkles, X } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

const TOUR_STEPS = [
  {
    title: "1. Ecosystem Heatmap",
    body: "Start on Overview: see the overall risk score and click any heatmap cell to inspect why a protocol is scored Safe or Watch.",
    route: "/",
  },
  {
    title: "2. Check a Wallet",
    body: "Inspect any wallet's Health Factor, collateral buffer, and 15% ETH drop stress test across lending protocols.",
    route: "/wallets/1/aave_v3/0x0000000000000000000000000000000000000001",
  },
  {
    title: "3. Run Cascade Simulator",
    body: "Click a crash preset (like -50% Crash or Black Thursday 2020) to simulate multi-round liquidations and bad debt.",
    route: "/simulator",
  },
  {
    title: "4. Create or Inspect Alerts",
    body: "Review real-time Health Factor and oracle staleness alerts or create a custom alert rule.",
    route: "/alerts",
  },
  {
    title: "5. Ask Risk Copilot",
    body: "Ask Risk Copilot any question in plain English—every answer is grounded in live or demo tool calls.",
    route: "/copilot",
  },
];

export function GuidedTour({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [step, setStep] = useState(0);
  const navigate = useNavigate();
  if (!open) return null;
  const current = TOUR_STEPS[step];

  const goTo = (idx: number) => {
    setStep(idx);
    navigate(TOUR_STEPS[idx].route);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Demo Tour"
    >
      <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl dark:border-slate-800 dark:bg-slate-900">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2 text-indigo-600 dark:text-indigo-400">
            <Sparkles className="h-5 w-5" />
            <span className="text-xs font-bold uppercase tracking-wider">
              Presenter Demo Tour ({step + 1}/{TOUR_STEPS.length})
            </span>
          </div>
          <button
            type="button"
            onClick={() => {
              localStorage.setItem("defi_risk_tour_done", "1");
              onClose();
            }}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
            aria-label="Dismiss tour"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <h3 className="text-xl font-bold text-slate-900 dark:text-slate-100">{current.title}</h3>
        <p className="mt-2 text-base leading-relaxed text-slate-600 dark:text-slate-300">{current.body}</p>

        <div className="mt-6 flex flex-wrap items-center justify-between gap-2">
          <div className="flex gap-1.5">
            {TOUR_STEPS.map((_, i) => (
              <span
                key={i}
                className={`h-2 w-6 rounded-full ${i === step ? "bg-indigo-600" : "bg-slate-200 dark:bg-slate-700"}`}
              />
            ))}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                localStorage.setItem("defi_risk_tour_done", "1");
                onClose();
              }}
              className="rounded-lg px-3 py-1.5 text-sm font-medium text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              Skip
            </button>
            {step > 0 && (
              <button
                type="button"
                onClick={() => goTo(step - 1)}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium dark:border-slate-700"
              >
                Back
              </button>
            )}
            {step < TOUR_STEPS.length - 1 ? (
              <button
                type="button"
                onClick={() => goTo(step + 1)}
                className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-indigo-700"
              >
                Next <ArrowRight className="h-4 w-4" />
              </button>
            ) : (
              <button
                type="button"
                onClick={() => {
                  localStorage.setItem("defi_risk_tour_done", "1");
                  navigate("/copilot");
                  onClose();
                }}
                className="rounded-lg bg-emerald-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-emerald-700"
              >
                Finish & Ask Copilot
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

import { ArrowRight, Sparkles, X } from "lucide-react";
import { useState } from "react";

const TOUR_STEPS = [
  {
    title: "1. Ecosystem Safety at a Glance",
    body: "The Overview page answers one question: 'Is the DeFi lending market safe right now?' Check the overall gauge and plain-English headline first.",
  },
  {
    title: "2. Click Any Heatmap Cell",
    body: "Each row is a lending protocol (Aave v3, Compound v3, MakerDAO, Morpho Blue). Click any cell or score to see 'Why is this score X?' or drill into details.",
  },
  {
    title: "3. Inspect Wallets & Time-to-Liquidation",
    body: "Inside any protocol, see which wallets are closest to Health Factor 1.0, their trend arrow, and the exact asset price drop that would liquidate them.",
  },
  {
    title: "4. Stress-Test with the Cascade Simulator",
    body: "Use sliders or historical crash presets (like Black Thursday 2020) to see how liquidations ripple through DEX liquidity and whether bad debt appears.",
  },
  {
    title: "5. Trigger a Live Demo Crash",
    body: "Visit Settings and click 'Simulate a market crash' to watch alerts fire into the Alert Center in under 3 seconds!",
  },
];

export function GuidedTour({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [step, setStep] = useState(0);
  if (!open) return null;
  const current = TOUR_STEPS[step];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" role="dialog" aria-modal="true" aria-label="Guided Tour">
      <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl dark:border-slate-800 dark:bg-slate-900">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2 text-indigo-600 dark:text-indigo-400">
            <Sparkles className="h-5 w-5" />
            <span className="text-xs font-bold uppercase tracking-wider">Quick Guided Tour ({step + 1}/5)</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
            aria-label="Dismiss tour"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <h3 className="text-xl font-bold text-slate-900 dark:text-slate-100">{current.title}</h3>
        <p className="mt-2 text-base leading-relaxed text-slate-600 dark:text-slate-300">{current.body}</p>

        <div className="mt-6 flex items-center justify-between">
          <div className="flex gap-1.5">
            {TOUR_STEPS.map((_, i) => (
              <span
                key={i}
                className={`h-2 w-6 rounded-full ${i === step ? "bg-indigo-600" : "bg-slate-200 dark:bg-slate-700"}`}
              />
            ))}
          </div>
          <div className="flex gap-2">
            {step > 0 && (
              <button
                type="button"
                onClick={() => setStep((s) => s - 1)}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium dark:border-slate-700"
              >
                Back
              </button>
            )}
            {step < TOUR_STEPS.length - 1 ? (
              <button
                type="button"
                onClick={() => setStep((s) => s + 1)}
                className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-indigo-700"
              >
                Next <ArrowRight className="h-4 w-4" />
              </button>
            ) : (
              <button
                type="button"
                onClick={() => {
                  localStorage.setItem("defi_risk_tour_done", "1");
                  onClose();
                }}
                className="rounded-lg bg-emerald-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-emerald-700"
              >
                Got it!
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

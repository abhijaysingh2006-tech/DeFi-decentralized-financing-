import { X } from "lucide-react";

const GLOSSARY_TERMS = [
  {
    term: "Health Factor (HF)",
    plain: "A safety buffer score for a loan. Above 1.5 is Safe; below 1.0 means the loan can be liquidated immediately.",
  },
  {
    term: "Liquidation Threshold (LT)",
    plain: "The maximum percentage of collateral value a borrower can owe before liquidation triggers (e.g., 82.5%).",
  },
  {
    term: "Composite Risk Score (0–100)",
    plain: "Overall protocol stress score. Higher = riskier. Combines Oracle Health, Liquidity, Whale Concentration, Cascade Risk, and Near-Liquidation share.",
  },
  {
    term: "Liquidation Cascade",
    plain: "A chain reaction where falling prices trigger liquidations, which sell collateral into DEXs, pushing prices down even further.",
  },
  {
    term: "Bad Debt",
    plain: "Unpaid debt left behind when collateral loses value faster than liquidators can sell it.",
  },
  {
    term: "HHI (Whale Concentration)",
    plain: "Herfindahl-Hirschman Index (0 to 1). Measures whether debt is spread across many users (low) or dominated by a few whales (high).",
  },
  {
    term: "Oracle Staleness & Spread",
    plain: "How old a price feed is compared to its heartbeat, and how far it differs from live DEX trading prices.",
  },
];

export function GlossaryDrawer({ open, onClose }: { open: boolean; onClose: () => void }) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/40" role="dialog" aria-modal="true" aria-label="Risk Glossary">
      <div className="h-full w-full max-w-md overflow-y-auto bg-white p-6 shadow-xl dark:bg-slate-900">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-bold">Plain-English Glossary</h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
            aria-label="Close glossary"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
        <div className="space-y-4">
          {GLOSSARY_TERMS.map((item) => (
            <div key={item.term} className="rounded-lg border border-slate-200 p-3.5 dark:border-slate-800">
              <h3 className="font-semibold text-slate-900 dark:text-slate-100">{item.term}</h3>
              <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">{item.plain}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

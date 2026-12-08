import { Clock } from "lucide-react";
import { StatusBadge, type RiskStatus } from "./StatusBadge";

interface PlainEnglishCardProps {
  status: RiskStatus;
  summary: string;
  freshnessSeconds?: number;
}

export function PlainEnglishCard({ status, summary, freshnessSeconds }: PlainEnglishCardProps) {
  const isStale = (freshnessSeconds ?? 0) > 60;

  return (
    <section
      aria-label="In plain English summary"
      className="rounded-xl border border-indigo-100 bg-gradient-to-r from-indigo-50/70 via-white to-slate-50 p-4 shadow-sm dark:border-indigo-950/60 dark:from-indigo-950/30 dark:via-slate-900 dark:to-slate-900"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-xs font-bold uppercase tracking-wider text-indigo-700 dark:text-indigo-300">
            In plain English
          </span>
          <StatusBadge status={status} showDot />
        </div>
        {freshnessSeconds !== undefined && (
          <span
            className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${
              isStale
                ? "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300"
                : "text-slate-500 dark:text-slate-400"
            }`}
          >
            <Clock className="h-3 w-3" />
            updated {Math.round(freshnessSeconds)}s ago
          </span>
        )}
      </div>
      <p className="mt-2 text-base font-medium text-slate-900 dark:text-slate-100">{summary}</p>
    </section>
  );
}

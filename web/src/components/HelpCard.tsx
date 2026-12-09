import { AlertCircle, Clock, HelpCircle, RefreshCw } from "lucide-react";
import { useState, type ReactNode } from "react";

interface HelpCardProps {
  title: ReactNode;
  helpText?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
  freshnessSeconds?: number;
  isLoading?: boolean;
  error?: unknown;
  onRetry?: () => void;
  isEmpty?: boolean;
  emptyMessage?: string;
}

export function HelpCard({
  title,
  helpText,
  action,
  children,
  className = "",
  freshnessSeconds,
  isLoading = false,
  error = null,
  onRetry,
  isEmpty = false,
  emptyMessage = "No data available right now.",
}: HelpCardProps) {
  const [showHelp, setShowHelp] = useState(false);
  const isStale = (freshnessSeconds ?? 0) > 60;

  return (
    <section
      className={`rounded-xl border border-slate-200 bg-white p-5 shadow-sm transition-shadow duration-200 hover:shadow-md dark:border-slate-800 dark:bg-slate-900 ${className}`}
    >
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">{title}</h2>
          {helpText && (
            <button
              type="button"
              onClick={() => setShowHelp((s) => !s)}
              className="rounded-full p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
              aria-label="Toggle card explanation"
              title={helpText}
            >
              <HelpCircle className="h-4 w-4" />
            </button>
          )}
        </div>
        <div className="flex items-center gap-2">
          {freshnessSeconds !== undefined && (
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${
                isStale
                  ? "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300"
                  : "text-slate-400 dark:text-slate-500"
              }`}
            >
              <Clock className="h-3 w-3" />
              updated {Math.round(freshnessSeconds)}s ago
            </span>
          )}
          {action}
        </div>
      </div>

      {showHelp && helpText && (
        <div className="mb-3 rounded-lg bg-slate-50 p-3 text-sm text-slate-600 dark:bg-slate-800/70 dark:text-slate-300">
          {helpText}
        </div>
      )}

      {isLoading ? (
        <div className="space-y-2.5" aria-busy="true" aria-label="Loading">
          <div className="h-5 w-2/3 animate-pulse rounded bg-slate-200 dark:bg-slate-800" />
          <div className="h-24 w-full animate-pulse rounded-lg bg-slate-100 dark:bg-slate-800/70" />
        </div>
      ) : error ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-200">
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>Unable to load this section right now.</span>
          </div>
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rose-300 bg-white px-3 py-1 text-xs font-semibold text-rose-700 hover:bg-rose-50 dark:border-rose-800 dark:bg-slate-900 dark:text-rose-300"
            >
              <RefreshCw className="h-3.5 w-3.5" /> Retry
            </button>
          )}
        </div>
      ) : isEmpty ? (
        <div className="rounded-lg border border-dashed border-slate-200 p-6 text-center text-sm text-slate-500 dark:border-slate-800 dark:text-slate-400">
          {emptyMessage}
        </div>
      ) : (
        children
      )}
    </section>
  );
}

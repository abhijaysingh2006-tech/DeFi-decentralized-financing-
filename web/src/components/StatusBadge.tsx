import { AlertOctagon, AlertTriangle, CheckCircle2, Eye } from "lucide-react";

export type RiskStatus = "Safe" | "Watch" | "Danger" | "Critical" | string;

const STATUS_STYLES: Record<string, { bg: string; text: string; border: string; icon: typeof CheckCircle2; dot: string }> = {
  Safe: {
    bg: "bg-emerald-50 dark:bg-emerald-950/40",
    text: "text-emerald-800 dark:text-emerald-300",
    border: "border-emerald-200 dark:border-emerald-800",
    icon: CheckCircle2,
    dot: "🟢",
  },
  Watch: {
    bg: "bg-amber-50 dark:bg-amber-950/40",
    text: "text-amber-800 dark:text-amber-300",
    border: "border-amber-200 dark:border-amber-800",
    icon: Eye,
    dot: "🟡",
  },
  Danger: {
    bg: "bg-orange-50 dark:bg-orange-950/40",
    text: "text-orange-800 dark:text-orange-300",
    border: "border-orange-200 dark:border-orange-800",
    icon: AlertTriangle,
    dot: "🟠",
  },
  Critical: {
    bg: "bg-rose-50 dark:bg-rose-950/40",
    text: "text-rose-800 dark:text-rose-300",
    border: "border-rose-200 dark:border-rose-800",
    icon: AlertOctagon,
    dot: "🔴",
  },
};

export function StatusBadge({ status, showDot = false }: { status: RiskStatus; showDot?: boolean }) {
  const cfg = STATUS_STYLES[status] ?? STATUS_STYLES.Watch;
  const Icon = cfg.icon;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${cfg.bg} ${cfg.text} ${cfg.border}`}
      aria-label={`Status: ${status}`}
    >
      {showDot ? <span aria-hidden="true">{cfg.dot}</span> : <Icon className="h-3.5 w-3.5" aria-hidden="true" />}
      <span>{status}</span>
    </span>
  );
}

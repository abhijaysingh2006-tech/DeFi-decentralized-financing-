import type { ReactNode } from "react";

interface StatTileProps {
  label: ReactNode;
  value: ReactNode;
  tone?: "default" | "danger";
  align?: "left" | "center";
  action?: ReactNode;
}

export function StatTile({ label, value, tone = "default", align = "left", action }: StatTileProps) {
  const valueClass =
    tone === "danger"
      ? "text-rose-600 dark:text-rose-400"
      : "text-foreground";

  return (
    <div
      className={`rounded-xl border border-border/80 bg-surface-muted/70 px-4 py-3 transition-colors duration-150 ${
        align === "center" ? "text-center" : ""
      }`}
    >
      <div className="text-xs font-medium text-muted-foreground">{label}</div>
      <div className={`mt-1 flex items-center gap-2 ${align === "center" ? "justify-center" : "justify-between"}`}>
        <span className={`font-display text-xl font-bold tabular-nums ${valueClass}`}>{value}</span>
        {action}
      </div>
    </div>
  );
}

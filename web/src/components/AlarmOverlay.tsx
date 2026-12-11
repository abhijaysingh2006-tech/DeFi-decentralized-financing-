import { AlertOctagon, BellOff, CheckCircle2, Clock, VolumeX, X } from "lucide-react";
import { useEffect } from "react";
import { Link } from "react-router-dom";
import { useAlarm } from "../hooks/useAlarm";
import { useDataMode } from "../hooks/useDataMode";

export function AlarmOverlay() {
  const { dataMode } = useDataMode();
  const {
    criticalAlert,
    modalDismissed,
    toasts,
    acknowledgeAlert,
    snoozeAlert,
    muteAllOneHour,
    dismissModal,
    dismissToast,
  } = useAlarm();

  useEffect(() => {
    if (!criticalAlert || modalDismissed) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") dismissModal();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [criticalAlert, dismissModal, modalDismissed]);

  return (
    <>
      <div className="sr-only" aria-live="assertive">
        {criticalAlert ? `CRITICAL ${dataMode.toUpperCase()} ALERT: ${criticalAlert.message}` : ""}
      </div>

      {/* Flashing Red Banner (max 2Hz pulse, respects prefers-reduced-motion) */}
      {criticalAlert && (
        <div
          role="alert"
          className="border-b-2 border-rose-700 bg-rose-600 px-4 py-2 text-white"
        >
          <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2 text-xs font-semibold">
            <div className="flex items-center gap-2">
              <AlertOctagon className="h-4 w-4 motion-safe:animate-pulse" />
              <span className="rounded bg-white/20 px-1.5 py-0.5 uppercase">
                {dataMode === "demo" ? "DEMO" : "LIVE"}
              </span>
              <span>CRITICAL ALARM: {criticalAlert.message}</span>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => void acknowledgeAlert(criticalAlert.id)}
                className="rounded bg-white px-2.5 py-1 text-rose-700 hover:bg-rose-50"
              >
                Acknowledge (Stop Sound)
              </button>
              <button
                type="button"
                onClick={muteAllOneHour}
                className="rounded border border-white/50 px-2.5 py-1 hover:bg-white/10"
              >
                Mute 1h
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Full-Screen Critical Alarm Modal (non-focus-trapping, Escape closes) */}
      {criticalAlert && !modalDismissed && (
        <div
          role="alertdialog"
          aria-labelledby="critical-alarm-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-rose-950/75 p-4 backdrop-blur-sm"
        >
          <div className="w-full max-w-xl rounded-2xl border-2 border-rose-500 bg-white p-6 shadow-2xl dark:bg-slate-900">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-2.5 text-rose-600 dark:text-rose-400">
                <AlertOctagon className="h-7 w-7 motion-safe:animate-pulse" />
                <div>
                  <span className="inline-block rounded bg-rose-100 px-2 py-0.5 text-[11px] font-bold uppercase text-rose-800 dark:bg-rose-950 dark:text-rose-200">
                    {dataMode === "demo" ? "DEMO ALARM" : "LIVE CRITICAL ALARM"}
                  </span>
                  <h2 id="critical-alarm-title" className="mt-1 text-xl font-bold text-slate-900 dark:text-white">
                    Critical DeFi Risk Condition
                  </h2>
                </div>
              </div>
              <button
                type="button"
                onClick={dismissModal}
                aria-label="Close alarm modal"
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="mt-4 rounded-xl border border-rose-200 bg-rose-50/70 p-4 text-sm text-rose-950 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-100">
              <p className="font-semibold">{criticalAlert.message}</p>
              <div className="mt-2 flex flex-wrap gap-4 font-mono text-xs">
                <span>Scope: {criticalAlert.scope_key}</span>
                <span>Measured: {criticalAlert.metric_value}</span>
                <span>Threshold: {criticalAlert.threshold}</span>
              </div>
            </div>

            <div className="mt-4 space-y-1 text-xs text-slate-600 dark:text-slate-300">
              <p className="font-semibold text-slate-900 dark:text-slate-100">Recommended Checks:</p>
              <ul className="list-disc pl-5 space-y-1">
                <li>Inspect the affected protocol or wallet Health Factor buffer in Alert Center.</li>
                <li>Verify Chainlink vs DEX oracle prices on Oracle Monitor for stale or manipulated feeds.</li>
              </ul>
              <p className="pt-1 italic text-slate-500">Risk analytics only, not financial advice.</p>
            </div>

            <div className="mt-5 flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void acknowledgeAlert(criticalAlert.id)}
                className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-700"
              >
                <CheckCircle2 className="h-4 w-4" /> Acknowledge
              </button>
              <button
                type="button"
                onClick={() => void snoozeAlert(criticalAlert.id, 15)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-2 text-xs font-semibold hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-800"
              >
                <Clock className="h-3.5 w-3.5" /> Snooze 15m
              </button>
              <button
                type="button"
                onClick={() => void snoozeAlert(criticalAlert.id, 60)}
                className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-semibold hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-800"
              >
                Snooze 1h
              </button>
              <button
                type="button"
                onClick={() => void snoozeAlert(criticalAlert.id, 720)}
                className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-semibold hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-800"
              >
                Until tomorrow
              </button>
              <button
                type="button"
                onClick={muteAllOneHour}
                className="inline-flex items-center gap-1 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs font-semibold text-amber-800 hover:bg-amber-100 dark:border-amber-800 dark:bg-amber-950/50 dark:text-amber-200"
              >
                <VolumeX className="h-3.5 w-3.5" /> Mute all 1h
              </button>
              <Link
                to="/alerts"
                onClick={dismissModal}
                className="ml-auto text-xs font-semibold text-indigo-600 hover:underline dark:text-indigo-400"
              >
                Open Alert Center
              </Link>
            </div>
          </div>
        </div>
      )}

      {/* Info / Warning / Resolved Toast Stack */}
      {toasts.length > 0 && (
        <div className="fixed bottom-16 right-5 z-40 flex max-w-sm flex-col gap-2">
          {toasts.map((t) => (
            <div
              key={t.id}
              role="status"
              className={`flex items-start justify-between gap-2 rounded-xl border px-3.5 py-2.5 text-xs shadow-lg ${
                t.severity === "resolved"
                  ? "border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950 dark:text-emerald-200"
                  : t.severity === "warning"
                    ? "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-200"
                    : "border-slate-200 bg-white text-slate-800 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
              }`}
            >
              <div>
                <span className="mr-1.5 font-bold uppercase">
                  [{t.dataSource === "demo" ? "DEMO" : "LIVE"}] {t.severity}
                </span>
                <span>{t.message}</span>
              </div>
              <button
                type="button"
                onClick={() => dismissToast(t.id)}
                aria-label="Dismiss alert toast"
                className="opacity-70 hover:opacity-100"
              >
                <BellOff className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>
      )}
    </>
  );
}

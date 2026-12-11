import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellPlus, Check, Clock, Download, RefreshCw, Send, Volume2, VolumeX } from "lucide-react";
import { useState, type FormEvent } from "react";
import { HelpCard } from "../components/HelpCard";
import { PlainEnglishCard } from "../components/PlainEnglishCard";
import { StatusBadge } from "../components/StatusBadge";
import { useAlarm } from "../hooks/useAlarm";
import { useDataMode } from "../hooks/useDataMode";
import { apiFetch } from "../lib/api";
import { narrateAlerts } from "../lib/narrative";

interface AlertItem {
  id: number;
  severity: string;
  status: string;
  message: string;
  metric_value: number;
  acknowledged_by?: string | null;
  created_at: string;
}

interface AlarmStateItem {
  alert_id: number;
  state: string;
  repeat_count: number;
  max_repeats: number;
  acknowledged_by: string | null;
  acknowledged_at: string | null;
}

interface DeliveryItem {
  id: number;
  alert_id: number;
  channel: string;
  status: string;
  attempts: number;
  latency_ms: number;
  last_error: string | null;
  created_at: string;
}

interface AlertRuleItem {
  id: number;
  name: string;
  metric: string;
  operator: string;
  threshold: number;
  clear_threshold: number;
  severity: string;
  channels: string[];
  enabled: boolean;
}

export function AlertsPage() {
  const qc = useQueryClient();
  const { dataMode } = useDataMode();
  const { soundEnabled, toggleSound } = useAlarm();
  const [sevFilter, setSevFilter] = useState<string>("all");
  const [name, setName] = useState("Watch Health Factor (<1.20)");
  const [metric, setMetric] = useState("health_factor");
  const [operator, setOperator] = useState("lt");
  const [threshold, setThreshold] = useState(1.2);
  const [clearThreshold, setClearThreshold] = useState(1.3);
  const [severity, setSeverity] = useState("warning");
  const [channel, setChannel] = useState("in_app");
  const [testResult, setTestResult] = useState<string | null>(null);
  const [resendNotice, setResendNotice] = useState<{
    alertId: number;
    text: string;
    needsDemoEnable: boolean;
  } | null>(null);

  const alertsQ = useQuery({
    queryKey: ["alerts", dataMode],
    queryFn: () => apiFetch<{ alerts: AlertItem[] }>("/v1/alerts?limit=50", { dataMode }),
    refetchInterval: 5000,
  });

  const rulesQ = useQuery({
    queryKey: ["alert-rules", dataMode],
    queryFn: () => apiFetch<{ rules: AlertRuleItem[] }>("/v1/alert-rules", { dataMode }),
  });

  const ackMut = useMutation({
    mutationFn: (id: number) => apiFetch(`/v1/alerts/${id}/ack`, { method: "POST", dataMode }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["alerts", dataMode] }),
  });

  const snoozeMut = useMutation({
    mutationFn: (id: number) =>
      apiFetch(`/v1/alerts/${id}/snooze`, { method: "POST", dataMode, body: JSON.stringify({ minutes: 30 }) }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["alerts", dataMode] }),
  });

  const deliveriesQ = useQuery({
    queryKey: ["alert-deliveries", dataMode],
    queryFn: () => apiFetch<{ deliveries: DeliveryItem[] }>("/v1/alerts/deliveries?limit=100", { dataMode }),
    refetchInterval: 5000,
  });

  const alarmStatesQ = useQuery({
    queryKey: ["alarm-states", dataMode],
    queryFn: () => apiFetch<{ alarm_states: AlarmStateItem[] }>("/v1/alerts/alarm-states", { dataMode }),
    refetchInterval: 5000,
  });

  const resendMut = useMutation({
    mutationFn: (id: number) =>
      apiFetch<{
        alert_id: number;
        results: Array<{ channel: string; ok: boolean; error?: string | null }>;
        skipped_reason?: string | null;
      }>(`/v1/alerts/${id}/resend`, { method: "POST", dataMode }),
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: ["alert-deliveries", dataMode] });
      const summary = res.results
        .map((r) => `${r.channel}: ${r.ok ? "sent" : `failed (${r.error ?? "error"})`}`)
        .join(" • ");
      setResendNotice({
        alertId: res.alert_id,
        text: res.skipped_reason ? `${summary}. ${res.skipped_reason}` : `Alert #${res.alert_id} resent -> ${summary}`,
        needsDemoEnable: Boolean(res.skipped_reason),
      });
    },
  });

  const enableDemoExternalAndResend = async (alertId: number) => {
    const cur = await apiFetch<{
      routing: Record<string, string[]>;
      quiet_hours_enabled: boolean;
      quiet_hours_start: string;
      quiet_hours_end: string;
      timezone: string;
      digest_enabled: boolean;
      escalation_minutes: number;
    }>("/v1/notifications/settings", { dataMode });
    await apiFetch("/v1/notifications/settings", {
      method: "PUT",
      dataMode,
      body: JSON.stringify({
        routing: cur.routing,
        quiet_hours_enabled: cur.quiet_hours_enabled,
        quiet_hours_start: cur.quiet_hours_start,
        quiet_hours_end: cur.quiet_hours_end,
        timezone: cur.timezone,
        digest_enabled: cur.digest_enabled,
        send_demo_external: true,
        escalation_minutes: cur.escalation_minutes,
      }),
    });
    void qc.invalidateQueries({ queryKey: ["notif-settings", dataMode] });
    resendMut.mutate(alertId);
  };

  const filteredAlerts = (alertsQ.data?.alerts ?? []).filter(
    (a) => sevFilter === "all" || a.severity === sevFilter,
  );

  const exportCsv = () => {
    const header = "id,severity,status,metric_value,message,created_at\n";
    const rows = filteredAlerts
      .map((a) => `${a.id},${a.severity},${a.status},${a.metric_value},"${a.message.replace(/"/g, '""')}",${a.created_at}`)
      .join("\n");
    const blob = new Blob([header + rows], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${dataMode}-alerts.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const createRule = async (e: FormEvent) => {
    e.preventDefault();
    await apiFetch("/v1/alert-rules", {
      method: "POST",
      body: JSON.stringify({
        name,
        metric,
        operator,
        threshold,
        clear_threshold: clearThreshold,
        severity,
        scope_type: metric === "health_factor" ? "wallet" : "protocol",
        scope_value: "*",
        channels: [channel],
      }),
    });
    void qc.invalidateQueries({ queryKey: ["alert-rules"] });
  };

  const sendTest = async () => {
    const res = await apiFetch<{ ok: boolean; channel: string }>("/v1/alert-rules/test", {
      method: "POST",
      body: JSON.stringify({ channel }),
    });
    setTestResult(res.ok ? `Test alert sent to ${res.channel}` : `Failed sending to ${res.channel}`);
  };

  const narrative = narrateAlerts(alertsQ.data?.alerts);

  return (
    <div className="space-y-6">
      <PlainEnglishCard status={narrative.status} summary={narrative.summary} />

      <div className="grid gap-6 lg:grid-cols-2">
      {/* Rule Builder Wizard */}
      <HelpCard
        title="Alert Rule Builder"
        helpText="Pick what to watch, when to trigger (and clear to prevent flapping), how loud, and where to send."
      >
        <form onSubmit={(e) => void createRule(e)} className="space-y-3 text-sm">
          <div>
            <label className="block font-medium mb-1">Rule Name</label>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full rounded-lg border border-slate-200 px-3 py-1.5 dark:border-slate-700 dark:bg-slate-800"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-medium mb-1">1. Pick What (Metric)</label>
              <select
                value={metric}
                onChange={(e) => setMetric(e.target.value)}
                className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-800"
              >
                <option value="health_factor">Health Factor</option>
                <option value="composite_score">Composite Risk Score</option>
                <option value="oracle_severity">Oracle Severity</option>
              </select>
            </div>
            <div>
              <label className="block font-medium mb-1">2. Condition</label>
              <select
                value={operator}
                onChange={(e) => setOperator(e.target.value)}
                className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-800"
              >
                <option value="lt">Drops Below (&lt;)</option>
                <option value="gt">Rises Above (&gt;)</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-medium mb-1">Trigger Threshold</label>
              <input
                type="number"
                step="0.01"
                value={threshold}
                onChange={(e) => setThreshold(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-200 px-3 py-1.5 dark:border-slate-700 dark:bg-slate-800"
              />
            </div>
            <div>
              <label className="block font-medium mb-1">Clear Threshold (Hysteresis)</label>
              <input
                type="number"
                step="0.01"
                value={clearThreshold}
                onChange={(e) => setClearThreshold(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-200 px-3 py-1.5 dark:border-slate-700 dark:bg-slate-800"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-medium mb-1">3. How Loud (Severity)</label>
              <select
                value={severity}
                onChange={(e) => setSeverity(e.target.value)}
                className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-800"
              >
                <option value="info">Info</option>
                <option value="warning">Warning</option>
                <option value="critical">Critical</option>
              </select>
            </div>
            <div>
              <label className="block font-medium mb-1">4. Where to Send</label>
              <select
                value={channel}
                onChange={(e) => setChannel(e.target.value)}
                className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-800"
              >
                <option value="in_app">In-App Alert Center</option>
                <option value="webhook">HMAC Webhook</option>
                <option value="discord">Discord</option>
                <option value="telegram">Telegram</option>
                <option value="pagerduty">PagerDuty</option>
              </select>
            </div>
          </div>

          <div className="rounded-lg bg-slate-50 p-3 text-xs text-slate-600 dark:bg-slate-800/60 dark:text-slate-300">
            <strong>Live Preview:</strong> Fire a <strong>{severity}</strong> alert to <strong>{channel}</strong> when{" "}
            <code>{metric}</code> is <code>{operator}</code> <strong>{threshold}</strong> (auto-resolve at{" "}
            <strong>{clearThreshold}</strong>).
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="submit"
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 font-semibold text-white hover:bg-indigo-700"
            >
              <BellPlus className="h-4 w-4" /> Create Rule
            </button>
            <button
              type="button"
              onClick={() => void sendTest()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-2 font-medium dark:border-slate-700"
            >
              <Send className="h-4 w-4" /> Send test alert
            </button>
          </div>
          {testResult && <p className="text-xs text-emerald-600">{testResult}</p>}
        </form>

        <div className="mt-6">
          <h3 className="mb-2 text-xs font-semibold uppercase text-slate-500">Active Rules ({rulesQ.data?.rules.length ?? 0})</h3>
          <ul className="space-y-2 text-xs">
            {(rulesQ.data?.rules ?? []).map((r) => (
              <li key={r.id} className="flex items-center justify-between rounded border border-slate-200 p-2 dark:border-slate-800">
                <span>
                  <strong>{r.name}</strong> ({r.metric} {r.operator} {r.threshold})
                </span>
                <span className="uppercase text-slate-500">{r.severity}</span>
              </li>
            ))}
          </ul>
        </div>
      </HelpCard>

      {/* Alert Center Timeline */}
      <HelpCard
        title="Alert Center Timeline"
        helpText="Acknowledge, snooze, or resend active alerts. Delivery status per channel appears below each alert."
        isLoading={alertsQ.isLoading}
        error={alertsQ.error}
        onRetry={() => void alertsQ.refetch()}
        isEmpty={!alertsQ.isLoading && filteredAlerts.length === 0}
        emptyMessage="No alerts matching this filter."
        action={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void toggleSound()}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold dark:border-slate-700"
            >
              {soundEnabled ? <Volume2 className="h-3.5 w-3.5 text-emerald-600" /> : <VolumeX className="h-3.5 w-3.5 text-slate-400" />}
              {soundEnabled ? "Sound On" : "Sound Off"}
            </button>
            <select
              value={sevFilter}
              onChange={(e) => setSevFilter(e.target.value)}
              aria-label="Filter alerts by severity"
              className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-800"
            >
              <option value="all">All Severities</option>
              <option value="critical">Critical</option>
              <option value="warning">Warning</option>
              <option value="info">Info</option>
            </select>
            <button
              type="button"
              onClick={exportCsv}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-semibold hover:bg-slate-50 dark:border-slate-700"
            >
              <Download className="h-3.5 w-3.5" /> CSV
            </button>
          </div>
        }
      >
        {resendNotice && (
          <div
            className={`mb-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border p-2.5 text-xs ${
              resendNotice.needsDemoEnable
                ? "border-amber-200 bg-amber-50 text-amber-900 dark:border-amber-900/50 dark:bg-amber-950/30 dark:text-amber-200"
                : "border-emerald-200 bg-emerald-50 text-emerald-900 dark:border-emerald-900/50 dark:bg-emerald-950/30 dark:text-emerald-200"
            }`}
          >
            <span>{resendNotice.text}</span>
            {resendNotice.needsDemoEnable && (
              <button
                type="button"
                onClick={() => void enableDemoExternalAndResend(resendNotice.alertId)}
                className="rounded bg-indigo-600 px-2.5 py-1 font-semibold text-white hover:bg-indigo-700"
              >
                Enable Demo → Telegram &amp; Resend
              </button>
            )}
          </div>
        )}
        <ul className="space-y-3">
          {filteredAlerts.map((a) => {
            const dels = (deliveriesQ.data?.deliveries ?? []).filter((d) => d.alert_id === a.id);
            const st = (alarmStatesQ.data?.alarm_states ?? []).find((s) => s.alert_id === a.id);
            return (
              <li key={a.id} className="rounded-lg border border-slate-200 p-3.5 text-sm dark:border-slate-800">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge status={a.severity === "critical" ? "Critical" : a.severity === "warning" ? "Watch" : "Safe"} />
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-xs capitalize dark:bg-slate-800">{a.status}</span>
                    {st && (
                      <span className="rounded bg-indigo-50 px-2 py-0.5 text-[11px] font-semibold text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
                        {st.state} • Repeats {st.repeat_count}/{st.max_repeats}
                      </span>
                    )}
                    {(st?.acknowledged_by || a.acknowledged_by) && (
                      <span className="text-[11px] text-emerald-700 dark:text-emerald-300">
                        Ack by {st?.acknowledged_by ?? a.acknowledged_by}
                        {st?.acknowledged_at ? ` at ${new Date(st.acknowledged_at).toLocaleTimeString()}` : ""}
                      </span>
                    )}
                  </div>
                  <span className="text-xs text-slate-400">{new Date(a.created_at).toLocaleTimeString()}</span>
                </div>
                <p className="mt-2 text-slate-800 dark:text-slate-200">{a.message}</p>
                {dels.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {dels.map((d) => (
                      <span
                        key={d.id}
                        title={d.last_error ?? `${d.attempts} attempt(s) • ${d.latency_ms}ms`}
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                          d.status === "sent"
                            ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                            : "bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300"
                        }`}
                      >
                        {d.channel}: {d.status} ({d.latency_ms}ms)
                      </span>
                    ))}
                  </div>
                )}
                <div className="mt-2.5 flex flex-wrap gap-2">
                  {a.status === "active" && (
                    <>
                      <button
                        type="button"
                        onClick={() => ackMut.mutate(a.id)}
                        className="inline-flex items-center gap-1 rounded border border-slate-200 px-2.5 py-1 text-xs hover:bg-slate-100 dark:border-slate-700"
                      >
                        <Check className="h-3.5 w-3.5" /> Acknowledge
                      </button>
                      <button
                        type="button"
                        onClick={() => snoozeMut.mutate(a.id)}
                        className="inline-flex items-center gap-1 rounded border border-slate-200 px-2.5 py-1 text-xs hover:bg-slate-100 dark:border-slate-700"
                      >
                        <Clock className="h-3.5 w-3.5" /> Snooze 30m
                      </button>
                    </>
                  )}
                  <button
                    type="button"
                    onClick={() => resendMut.mutate(a.id)}
                    className="inline-flex items-center gap-1 rounded border border-slate-200 px-2.5 py-1 text-xs hover:bg-slate-100 dark:border-slate-700"
                  >
                    <RefreshCw className="h-3.5 w-3.5" /> Resend
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      </HelpCard>
    </div>
    </div>
  );
}

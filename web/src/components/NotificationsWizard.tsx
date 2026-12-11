import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, HelpCircle, Send, Volume2, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { useAlarm } from "../hooks/useAlarm";
import { useDataMode } from "../hooks/useDataMode";
import { apiFetch } from "../lib/api";
import { HelpCard } from "./HelpCard";

interface ChannelStatus {
  channel: string;
  status: "connected" | "not_configured" | "failing";
  reason: string | null;
}

interface NotifSettingsResp {
  routing: Record<string, string[]>;
  quiet_hours_enabled: boolean;
  quiet_hours_start: string;
  quiet_hours_end: string;
  timezone: string;
  digest_enabled: boolean;
  send_demo_external: boolean;
  escalation_minutes: number;
  channels: ChannelStatus[];
}

const CHANNEL_GUIDES: Record<string, { label: string; envVars: string; guide: string }> = {
  in_app: {
    label: "In-App Alarm (Built-in)",
    envVars: "Zero keys required",
    guide: "Always active. Uses Web Audio API tones, flashing banner, tab title, and full-screen modal.",
  },
  telegram: {
    label: "Telegram Bot",
    envVars: "TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID",
    guide: "1. Message @BotFather on Telegram -> /newbot to get your token. 2. Message your bot and open /getUpdates (or @userinfobot) to get TELEGRAM_CHAT_ID. 3. Add both to .env.",
  },
  discord: {
    label: "Discord Webhook",
    envVars: "DISCORD_WEBHOOK_URL",
    guide: "In Discord Server Settings -> Integrations -> Webhooks -> New Webhook, copy the https:// URL into .env.",
  },
  ntfy: {
    label: "ntfy Push (Phone / Desktop)",
    envVars: "NTFY_TOPIC, NTFY_SERVER",
    guide: "Install the free ntfy app on iOS/Android, subscribe to a private topic name, and set NTFY_TOPIC in .env.",
  },
  email: {
    label: "Email (SMTP)",
    envVars: "SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, ALERT_EMAIL_TO",
    guide: "Add your SMTP host/port/credentials and recipient address in .env. Sends both plain-text and HTML alerts.",
  },
  web_push: {
    label: "Browser Web Push (VAPID)",
    envVars: "VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY",
    guide: "Generate VAPID keys locally and add them to .env to receive background browser push notifications.",
  },
  webhook: {
    label: "Generic HMAC Webhook",
    envVars: "ALERT_WEBHOOK_URL, ALERT_WEBHOOK_SECRET",
    guide: "Any HTTPS endpoint. Payloads are signed with X-Signature-256 HMAC-SHA256.",
  },
  twilio: {
    label: "Twilio SMS / WhatsApp (Optional)",
    envVars: "TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM, ALERT_PHONE_TO",
    guide: "Paid/trial service only: Twilio trial accounts can only message verified phone numbers.",
  },
};

export function NotificationsWizard() {
  const qc = useQueryClient();
  const { dataMode } = useDataMode();
  const { volume, setVolume, escalationMinutes, setEscalationMinutes, soundEnabled, toggleSound, testAlarm } = useAlarm();
  const [step, setStep] = useState(1);
  const [selectedChannels, setSelectedChannels] = useState<string[]>(["in_app", "telegram", "ntfy"]);
  const [routing, setRouting] = useState<Record<string, string[]>>({
    info: ["in_app"],
    warning: ["in_app", "telegram", "ntfy"],
    critical: ["in_app", "telegram", "discord", "ntfy", "email", "web_push", "webhook"],
  });
  const [quietEnabled, setQuietEnabled] = useState(true);
  const [quietStart, setQuietStart] = useState("23:00");
  const [quietEnd, setQuietEnd] = useState("07:00");
  const [timezone, setTimezone] = useState("Asia/Kolkata");
  const [digestEnabled, setDigestEnabled] = useState(false);
  const [sendDemoExternal, setSendDemoExternal] = useState(false);
  const [testResults, setTestResults] = useState<Record<string, { ok: boolean; msg: string }>>({});
  const [testAlarmResults, setTestAlarmResults] = useState<
    Array<{ channel: string; ok: boolean; error?: string | null }> | null
  >(null);
  const [ntfyDraftTopic, setNtfyDraftTopic] = useState(() => `defi-risk-${Math.random().toString(16).slice(2, 14)}`);
  const [saveMsg, setSaveMsg] = useState<string | null>(null);

  const regenerateNtfyTopic = () => {
    const arr = new Uint8Array(8);
    if (typeof window !== "undefined" && window.crypto?.getRandomValues) {
      window.crypto.getRandomValues(arr);
    } else {
      for (let i = 0; i < arr.length; i++) arr[i] = Math.floor(Math.random() * 256);
    }
    const hex = Array.from(arr, (b) => b.toString(16).padStart(2, "0")).join("");
    setNtfyDraftTopic(`defi-risk-${hex}`);
  };

  const runPhoneTestAlarm = async () => {
    try {
      const res = await apiFetch<{
        alert_id: number;
        results: Array<{ channel: string; ok: boolean; error?: string | null }>;
      }>("/v1/notifications/test-alarm", { method: "POST", dataMode });
      setTestAlarmResults(res.results);
    } catch (e) {
      setTestAlarmResults([{ channel: "phone_alarm", ok: false, error: String(e) }]);
    }
  };

  const settingsQ = useQuery({
    queryKey: ["notif-settings", dataMode],
    queryFn: () => apiFetch<NotifSettingsResp>("/v1/notifications/settings", { dataMode }),
  });

  useEffect(() => {
    if (!settingsQ.data) return;
    setRouting(settingsQ.data.routing);
    setQuietEnabled(settingsQ.data.quiet_hours_enabled);
    setQuietStart(settingsQ.data.quiet_hours_start);
    setQuietEnd(settingsQ.data.quiet_hours_end);
    setTimezone(settingsQ.data.timezone);
    setDigestEnabled(settingsQ.data.digest_enabled);
    setSendDemoExternal(settingsQ.data.send_demo_external);
  }, [settingsQ.data]);

  const saveMut = useMutation({
    mutationFn: () =>
      apiFetch("/v1/notifications/settings", {
        method: "PUT",
        dataMode,
        body: JSON.stringify({
          routing,
          quiet_hours_enabled: quietEnabled,
          quiet_hours_start: quietStart,
          quiet_hours_end: quietEnd,
          timezone,
          digest_enabled: digestEnabled,
          send_demo_external: sendDemoExternal,
          escalation_minutes: escalationMinutes,
        }),
      }),
    onSuccess: () => {
      setSaveMsg("Notification routing & quiet hours saved.");
      void qc.invalidateQueries({ queryKey: ["notif-settings", dataMode] });
    },
  });

  const runChannelTest = async (ch: string) => {
    try {
      const res = await apiFetch<{ ok: boolean; message: string }>("/v1/notifications/test", {
        method: "POST",
        dataMode,
        body: JSON.stringify({ channel: ch }),
      });
      setTestResults((p) => ({ ...p, [ch]: { ok: res.ok, msg: res.message } }));
    } catch (e) {
      setTestResults((p) => ({ ...p, [ch]: { ok: false, msg: String(e) } }));
    }
  };

  const toggleRouteChannel = (sev: string, ch: string) => {
    setRouting((prev) => {
      const cur = prev[sev] ?? ["in_app"];
      const next = cur.includes(ch) ? cur.filter((x) => x !== ch) : [...cur, ch];
      return { ...prev, [sev]: next.length ? next : ["in_app"] };
    });
  };

  const statuses = settingsQ.data?.channels ?? [];

  return (
    <HelpCard
      title="Notifications & Alarm Setup Wizard"
      helpText="Configure in-app alarm sound, external channels (secrets stay in .env only), severity routing, and Asia/Kolkata quiet hours."
      isLoading={settingsQ.isLoading}
      error={settingsQ.error}
      onRetry={() => void settingsQ.refetch()}
    >
      {/* Channel Status Strip */}
      <div className="mb-5 grid grid-cols-[repeat(auto-fit,minmax(165px,1fr))] gap-2.5">
        {statuses.map((st) => (
          <div
            key={st.channel}
            className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5 text-xs dark:border-slate-800 dark:bg-slate-800/40"
          >
            <div className="flex items-center justify-between font-semibold">
              <span className="capitalize">{st.channel.replace("_", " ")}</span>
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${
                  st.status === "connected"
                    ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                    : st.status === "failing"
                      ? "bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300"
                      : "bg-slate-200 text-slate-600 dark:bg-slate-700 dark:text-slate-300"
                }`}
              >
                {st.status.replace("_", " ")}
              </span>
            </div>
            {st.reason && <p className="mt-1 text-[11px] text-slate-500">{st.reason}</p>}
          </div>
        ))}
      </div>

      {/* In-App Alarm Volume & Escalation Controls */}
      <div className="mb-5 flex flex-wrap items-center gap-4 rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs dark:border-slate-800 dark:bg-slate-800/40">
        <button
          type="button"
          onClick={() => void toggleSound()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 font-semibold text-white hover:bg-indigo-700"
        >
          <Volume2 className="h-3.5 w-3.5" /> {soundEnabled ? "Alarm Sound: ON" : "Enable Alarm Sound"}
        </button>
        <button
          type="button"
          onClick={() => void testAlarm()}
          className="rounded-lg border border-slate-300 px-3 py-1.5 font-semibold hover:bg-white dark:border-slate-700"
        >
          Test Alarm Tone
        </button>
        <label className="flex items-center gap-2">
          <span>Volume</span>
          <input
            type="range"
            min={0.1}
            max={1}
            step={0.05}
            value={volume}
            onChange={(e) => setVolume(Number(e.target.value))}
            className="w-24 accent-indigo-600"
          />
        </label>
        <label className="flex items-center gap-2">
          <span>Re-alarm every (min)</span>
          <input
            type="number"
            min={1}
            max={60}
            value={escalationMinutes}
            onChange={(e) => setEscalationMinutes(Number(e.target.value))}
            className="w-16 rounded border border-slate-300 px-2 py-1 dark:border-slate-700 dark:bg-slate-900"
          />
        </label>
      </div>

      {/* Honest Limits Banner */}
      <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50/80 p-3 text-xs text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
        <strong>Honest Limits (Phone Alarms):</strong> Mobile OSes (Android &amp; iOS) control notification sounds and Do Not Disturb — a server cannot force a siren through DND. Instead, Critical alerts use <strong>repeat-until-ack every {escalationMinutes}m</strong>, <strong>ntfy Urgent priority (5)</strong>, and the phone DND checklist below.
      </div>

      {/* 5-Step Wizard Navigation */}
      <div className="mb-4 flex flex-wrap gap-2">
        {[
          [1, "1. Pick Channels"],
          [2, "2. Setup Guide"],
          [3, "3. Send Test"],
          [4, "4. Routing & Quiet Hours"],
          [5, "5. Review & Save"],
        ].map(([num, label]) => (
          <button
            key={num}
            type="button"
            onClick={() => setStep(Number(num))}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
              step === Number(num)
                ? "bg-indigo-600 text-white"
                : "border border-slate-200 text-slate-600 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-300"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {step === 1 && (
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4 text-xs">
          {Object.entries(CHANNEL_GUIDES).map(([key, info]) => {
            const checked = selectedChannels.includes(key);
            return (
              <label
                key={key}
                className="flex cursor-pointer items-center gap-2 rounded-lg border border-slate-200 p-2.5 hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-800/50"
              >
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() =>
                    setSelectedChannels((p) =>
                      p.includes(key) ? p.filter((x) => x !== key) : [...p, key],
                    )
                  }
                />
                <span className="font-semibold">{info.label}</span>
              </label>
            );
          })}
        </div>
      )}

      {step === 2 && (
        <div className="space-y-3 text-xs">
          {selectedChannels.map((ch) => {
            const g = CHANNEL_GUIDES[ch];
            if (!g) return null;
            return (
              <div key={ch} className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                <div className="flex items-center gap-1.5 font-bold">
                  <HelpCircle className="h-3.5 w-3.5 text-indigo-600" /> {g.label}
                </div>
                <p className="mt-1 font-mono text-[11px] text-slate-500">Env vars (.env only): {g.envVars}</p>
                <p className="mt-1 text-slate-600 dark:text-slate-300">{g.guide}</p>
                {ch === "telegram" && (
                  <p className="mt-1.5 rounded bg-indigo-50 p-2 text-[11px] text-indigo-900 dark:bg-indigo-950/40 dark:text-indigo-200">
                    Tip: Once your token and chat ID are in <code>.env</code>, send <code>/start</code> to your bot to verify allowlist linking, then use <code>/status</code>, <code>/ack</code>, <code>/snooze 30m</code>, or <code>/mute 1h</code>.
                  </p>
                )}
                {ch === "ntfy" && (
                  <div className="mt-2 space-y-1.5 rounded bg-slate-50 p-2.5 dark:bg-slate-800/50">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold">Random Private Topic:</span>
                      <code className="rounded bg-white px-2 py-0.5 font-mono text-[11px] dark:bg-slate-900">{ntfyDraftTopic}</code>
                      <button
                        type="button"
                        onClick={regenerateNtfyTopic}
                        className="rounded border border-slate-300 px-2 py-0.5 text-[11px] font-semibold hover:bg-white dark:border-slate-700"
                      >
                        Regenerate
                      </button>
                    </div>
                    <div className="text-[11px] text-slate-500">
                      Subscribe link: <code>ntfy://ntfy.sh/{ntfyDraftTopic}</code> • Apps:{" "}
                      <a href="https://play.google.com/store/apps/details?id=io.heckel.ntfy" target="_blank" rel="noreferrer" className="underline">Android</a> /{" "}
                      <a href="https://apps.apple.com/us/app/ntfy/id1625396347" target="_blank" rel="noreferrer" className="underline">iOS</a>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-800/40">
            <div className="font-bold">📱 Phone DND &amp; Sound Checklist</div>
            <ul className="mt-1.5 list-disc space-y-1 pl-4 text-slate-600 dark:text-slate-300">
              <li><strong>Android:</strong> Long-press ntfy &amp; Telegram notifications → enable <em>Override Do Not Disturb</em> for Urgent (priority 5) and your bot chat; set a loud custom alarm ringtone.</li>
              <li><strong>iPhone (iOS):</strong> Settings → Focus → add Telegram &amp; ntfy to <em>Allowed Apps</em> and enable <em>Time-Sensitive Notifications</em>.</li>
            </ul>
          </div>
        </div>
      )}

      {step === 3 && (
        <div className="space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-rose-200 bg-rose-50/70 p-3 dark:border-rose-900/50 dark:bg-rose-950/30">
            <div>
              <div className="font-bold text-rose-900 dark:text-rose-200">Phone Alarm Verification (2-Repeat Cycle)</div>
              <p className="text-[11px] text-rose-700 dark:text-rose-300">Sends a labeled [TEST ALARM] to Telegram &amp; ntfy so you can test sound + Acknowledge button.</p>
            </div>
            <button
              type="button"
              onClick={() => void runPhoneTestAlarm()}
              className="inline-flex items-center gap-1 rounded-lg bg-rose-600 px-3 py-1.5 font-semibold text-white hover:bg-rose-700"
            >
              <Send className="h-3.5 w-3.5" /> Send test alarm
            </button>
          </div>
          {testAlarmResults && (
            <div className="space-y-1 rounded-lg border border-slate-200 p-2.5 dark:border-slate-800">
              {testAlarmResults.map((r) => (
                <div key={r.channel} className="flex items-center justify-between">
                  <span className="font-semibold capitalize">{r.channel}</span>
                  <span className={r.ok ? "font-semibold text-emerald-600" : "font-semibold text-rose-600"}>
                    {r.ok ? "PASS (Sent)" : `FAIL: ${r.error ?? "Error"}`}
                  </span>
                </div>
              ))}
            </div>
          )}
          {selectedChannels.map((ch) => {
            const tr = testResults[ch];
            return (
              <div
                key={ch}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 p-2.5 dark:border-slate-800"
              >
                <span className="font-semibold capitalize">{ch.replace("_", " ")}</span>
                <div className="flex items-center gap-3">
                  {tr && (
                    <span className={`inline-flex items-center gap-1 font-semibold ${tr.ok ? "text-emerald-600" : "text-rose-600"}`}>
                      {tr.ok ? <CheckCircle2 className="h-3.5 w-3.5" /> : <XCircle className="h-3.5 w-3.5" />}
                      {tr.ok ? "PASS" : "FAIL"}: {tr.msg}
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={() => void runChannelTest(ch)}
                    className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1 font-semibold text-white hover:bg-indigo-700"
                  >
                    <Send className="h-3 w-3" /> Send test
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {step === 4 && (
        <div className="space-y-4 text-xs">
          {(["info", "warning", "critical"] as const).map((sev) => (
            <div key={sev} className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
              <div className="mb-2 font-bold uppercase">{sev} Routing</div>
              <div className="flex flex-wrap gap-2">
                {Object.keys(CHANNEL_GUIDES).map((ch) => (
                  <label key={ch} className="inline-flex items-center gap-1 rounded border border-slate-200 px-2 py-1 dark:border-slate-700">
                    <input
                      type="checkbox"
                      checked={(routing[sev] ?? []).includes(ch)}
                      onChange={() => toggleRouteChannel(sev, ch)}
                    />
                    <span>{ch}</span>
                  </label>
                ))}
              </div>
            </div>
          ))}

          <div className="grid gap-3 sm:grid-cols-4">
            <label className="flex items-center gap-2 font-medium">
              <input type="checkbox" checked={quietEnabled} onChange={(e) => setQuietEnabled(e.target.checked)} />
              Quiet hours (Critical only)
            </label>
            <label>
              Start
              <input
                type="time"
                value={quietStart}
                onChange={(e) => setQuietStart(e.target.value)}
                className="mt-1 w-full rounded border border-slate-200 px-2 py-1 dark:border-slate-700 dark:bg-slate-900"
              />
            </label>
            <label>
              End
              <input
                type="time"
                value={quietEnd}
                onChange={(e) => setQuietEnd(e.target.value)}
                className="mt-1 w-full rounded border border-slate-200 px-2 py-1 dark:border-slate-700 dark:bg-slate-900"
              />
            </label>
            <label>
              Timezone
              <input
                type="text"
                value={timezone}
                onChange={(e) => setTimezone(e.target.value)}
                className="mt-1 w-full rounded border border-slate-200 px-2 py-1 dark:border-slate-700 dark:bg-slate-900"
              />
            </label>
          </div>

          <div className="flex flex-wrap gap-4">
            <label className="flex items-center gap-2 font-medium">
              <input type="checkbox" checked={digestEnabled} onChange={(e) => setDigestEnabled(e.target.checked)} />
              Batch Info/Warning into daily digest
            </label>
            <label className="flex items-center gap-2 font-medium text-amber-700 dark:text-amber-300">
              <input
                type="checkbox"
                checked={sendDemoExternal}
                onChange={(e) => setSendDemoExternal(e.target.checked)}
              />
              Send demo alerts to my channels (tagged [DEMO - SAMPLE DATA])
            </label>
          </div>
        </div>
      )}

      {step === 5 && (
        <div className="space-y-3 text-xs">
          <div className="rounded-lg bg-slate-50 p-3 dark:bg-slate-800/50">
            <div>
              <strong>Quiet Hours:</strong> {quietEnabled ? `${quietStart}–${quietEnd} (${timezone})` : "Disabled"}
            </div>
            <div>
              <strong>Demo External Dispatch:</strong> {sendDemoExternal ? "Enabled ([DEMO - SAMPLE DATA])" : "Disabled (In-app only)"}
            </div>
            <div>
              <strong>Critical Escalation:</strong> Re-alarm every {escalationMinutes} min until acknowledged
            </div>
          </div>
          <button
            type="button"
            disabled={saveMut.isPending}
            onClick={() => saveMut.mutate()}
            className="rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
          >
            {saveMut.isPending ? "Saving..." : "Save Notification Settings"}
          </button>
          {saveMsg && <p className="font-semibold text-emerald-600">{saveMsg}</p>}
        </div>
      )}
    </HelpCard>
  );
}

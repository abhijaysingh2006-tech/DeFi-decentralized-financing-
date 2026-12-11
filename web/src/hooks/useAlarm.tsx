import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import {
  playWarningChime,
  startCriticalAlarmLoop,
  stopCriticalAlarmLoop,
  unlockAudioContext,
} from "../lib/alarmAudio";
import { apiFetch, type DataMode } from "../lib/api";
import { useDataMode } from "./useDataMode";

export interface AlarmAlertItem {
  id: number;
  rule_id: number;
  scope_key: string;
  severity: "info" | "warning" | "critical" | string;
  status: "active" | "acknowledged" | "snoozed" | "resolved" | string;
  message: string;
  metric_value: number;
  threshold: number;
  created_at: string;
}

interface AlarmToast {
  id: string;
  severity: string;
  message: string;
  dataSource: DataMode;
}

interface AlarmContextValue {
  soundEnabled: boolean;
  audioBlocked: boolean;
  volume: number;
  mutedUntil: number | null;
  escalationMinutes: number;
  activeAlerts: AlarmAlertItem[];
  criticalAlert: AlarmAlertItem | null;
  modalDismissed: boolean;
  toasts: AlarmToast[];
  enableSound: () => Promise<boolean>;
  toggleSound: () => Promise<void>;
  setVolume: (v: number) => void;
  setEscalationMinutes: (m: number) => void;
  testAlarm: () => Promise<void>;
  acknowledgeAlert: (id: number) => Promise<void>;
  snoozeAlert: (id: number, minutes: number) => Promise<void>;
  muteAllOneHour: () => void;
  dismissModal: () => void;
  dismissToast: (id: string) => void;
}

const AlarmContext = createContext<AlarmContextValue>({
  soundEnabled: false,
  audioBlocked: false,
  volume: 0.7,
  mutedUntil: null,
  escalationMinutes: 5,
  activeAlerts: [],
  criticalAlert: null,
  modalDismissed: false,
  toasts: [],
  enableSound: async () => false,
  toggleSound: async () => {},
  setVolume: () => {},
  setEscalationMinutes: () => {},
  testAlarm: async () => {},
  acknowledgeAlert: async () => {},
  snoozeAlert: async () => {},
  muteAllOneHour: () => {},
  dismissModal: () => {},
  dismissToast: () => {},
});

const CHANNEL_NAME = "defi_risk_alarm_sync";

export function AlarmProvider({ children }: { children: ReactNode }) {
  const { dataMode } = useDataMode();
  const qc = useQueryClient();
  const [soundEnabled, setSoundEnabledState] = useState(() => localStorage.getItem("defi_alarm_sound") === "1");
  const [audioBlocked, setAudioBlocked] = useState(false);
  const [volume, setVolumeState] = useState(() => Number(localStorage.getItem("defi_alarm_volume") ?? "0.75"));
  const [mutedUntil, setMutedUntil] = useState<number | null>(() => {
    const raw = localStorage.getItem("defi_alarm_muted_until");
    return raw ? Number(raw) : null;
  });
  const [escalationMinutes, setEscalationMinutesState] = useState(() =>
    Number(localStorage.getItem("defi_alarm_escalation_m") ?? "5"),
  );
  const [localAcked, setLocalAcked] = useState<Record<number, boolean>>({});
  const [modalDismissed, setModalDismissed] = useState(false);
  const [toasts, setToasts] = useState<AlarmToast[]>([]);
  const seenIdsRef = useRef<Set<number>>(new Set());
  const prevActiveCriticalRef = useRef<Set<number>>(new Set());
  const bcRef = useRef<BroadcastChannel | null>(null);

  const alertsQ = useQuery({
    queryKey: ["alarm-poll", dataMode],
    queryFn: () => apiFetch<{ alerts: AlarmAlertItem[] }>("/v1/alerts?limit=25", { dataMode }),
    refetchInterval: 3000,
    retry: 1,
  });

  const allAlerts = alertsQ.data?.alerts ?? [];
  const activeAlerts = allAlerts.filter((a) => a.status === "active" && !localAcked[a.id]);
  const criticalAlert = activeAlerts.find((a) => a.severity === "critical") ?? null;
  const isMuted = mutedUntil !== null && Date.now() < mutedUntil;

  const pushToast = useCallback((severity: string, message: string, dataSource: DataMode) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    setToasts((prev) => [...prev.slice(-3), { id, severity, message, dataSource }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 5500);
  }, []);

  const broadcast = useCallback((msg: Record<string, unknown>) => {
    try {
      bcRef.current?.postMessage(msg);
    } catch {
      // ignore if BroadcastChannel unavailable
    }
  }, []);

  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    const bc = new BroadcastChannel(CHANNEL_NAME);
    bcRef.current = bc;
    bc.onmessage = (ev: MessageEvent<Record<string, unknown>>) => {
      const d = ev.data;
      if (d?.type === "ack" && typeof d.id === "number") {
        setLocalAcked((s) => ({ ...s, [d.id as number]: true }));
        stopCriticalAlarmLoop();
      } else if (d?.type === "mute" && typeof d.until === "number") {
        setMutedUntil(d.until as number);
        stopCriticalAlarmLoop();
      } else if (d?.type === "sound" && typeof d.enabled === "boolean") {
        setSoundEnabledState(d.enabled as boolean);
        if (!d.enabled) stopCriticalAlarmLoop();
      }
    };
    return () => bc.close();
  }, []);

  // Reset seen tracking cleanly when switching Live <-> Demo so modes never mix
  useEffect(() => {
    seenIdsRef.current.clear();
    prevActiveCriticalRef.current.clear();
    setModalDismissed(false);
    stopCriticalAlarmLoop();
  }, [dataMode]);

  // Trigger tones, toasts, vibration, and resolved notices on alert updates
  useEffect(() => {
    if (!alertsQ.data) return;
    const currentCriticalIds = new Set(activeAlerts.filter((a) => a.severity === "critical").map((a) => a.id));

    // Check resolved critical alerts (hysteresis)
    for (const prevId of prevActiveCriticalRef.current) {
      const match = allAlerts.find((a) => a.id === prevId && a.status === "resolved");
      if (match) {
        pushToast("resolved", `Resolved: ${match.message}`, dataMode);
      }
    }
    prevActiveCriticalRef.current = currentCriticalIds;

    // Newly arrived active alerts
    for (const a of activeAlerts) {
      if (seenIdsRef.current.has(a.id)) continue;
      seenIdsRef.current.add(a.id);

      if (a.severity === "critical") {
        setModalDismissed(false);
        if (typeof navigator !== "undefined" && typeof navigator.vibrate === "function") {
          navigator.vibrate([250, 120, 250]);
        }
        if (soundEnabled && !isMuted) {
          const ok = startCriticalAlarmLoop(volume);
          if (!ok) setAudioBlocked(true);
        }
      } else if (a.severity === "warning") {
        pushToast("warning", a.message, dataMode);
        if (soundEnabled && !isMuted) {
          const ok = playWarningChime(volume);
          if (!ok) setAudioBlocked(true);
        }
      } else {
        pushToast("info", a.message, dataMode);
      }
    }

    if (!criticalAlert || isMuted || !soundEnabled) {
      stopCriticalAlarmLoop();
    }
  }, [alertsQ.data, activeAlerts, allAlerts, criticalAlert, dataMode, isMuted, pushToast, soundEnabled, volume]);

  // Tab title flashing for active Critical alerts
  useEffect(() => {
    const baseTitle = "DeFi Protocol Risk Engine";
    if (!criticalAlert) {
      document.title = baseTitle;
      return;
    }
    const count = activeAlerts.filter((a) => a.severity === "critical").length;
    let flip = false;
    const timer = setInterval(() => {
      flip = !flip;
      document.title = flip ? `CRITICAL - ${count} alert${count > 1 ? "s" : ""}` : baseTitle;
    }, 1000);
    return () => {
      clearInterval(timer);
      document.title = baseTitle;
    };
  }, [criticalAlert, activeAlerts]);

  // Re-alarm escalation timer for unacknowledged Critical alerts
  useEffect(() => {
    if (!criticalAlert || !soundEnabled || isMuted) return;
    const ms = Math.max(1, Math.min(60, escalationMinutes)) * 60_000;
    const timer = setInterval(() => {
      setModalDismissed(false);
      startCriticalAlarmLoop(volume);
    }, ms);
    return () => clearInterval(timer);
  }, [criticalAlert, escalationMinutes, isMuted, soundEnabled, volume]);

  const enableSound = useCallback(async () => {
    const ok = await unlockAudioContext();
    setAudioBlocked(!ok);
    setSoundEnabledState(true);
    localStorage.setItem("defi_alarm_sound", "1");
    broadcast({ type: "sound", enabled: true });
    if (ok) playWarningChime(volume);
    return ok;
  }, [broadcast, volume]);

  const toggleSound = useCallback(async () => {
    if (soundEnabled) {
      setSoundEnabledState(false);
      localStorage.setItem("defi_alarm_sound", "0");
      stopCriticalAlarmLoop();
      broadcast({ type: "sound", enabled: false });
    } else {
      await enableSound();
    }
  }, [broadcast, enableSound, soundEnabled]);

  const setVolume = useCallback((v: number) => {
    const clamped = Math.max(0.05, Math.min(1, v));
    setVolumeState(clamped);
    localStorage.setItem("defi_alarm_volume", String(clamped));
  }, []);

  const setEscalationMinutes = useCallback((m: number) => {
    const clamped = Math.max(1, Math.min(60, m));
    setEscalationMinutesState(clamped);
    localStorage.setItem("defi_alarm_escalation_m", String(clamped));
  }, []);

  const testAlarm = useCallback(async () => {
    const ok = await enableSound();
    pushToast(
      "warning",
      ok ? "Alarm sound test played (Warning chime)." : "Visual-only fallback (browser blocked audio).",
      dataMode,
    );
  }, [dataMode, enableSound, pushToast]);

  const acknowledgeAlert = useCallback(
    async (id: number) => {
      setLocalAcked((s) => ({ ...s, [id]: true }));
      stopCriticalAlarmLoop();
      broadcast({ type: "ack", id });
      try {
        await apiFetch(`/v1/alerts/${id}/ack`, { method: "POST", dataMode });
        void qc.invalidateQueries({ queryKey: ["alarm-poll", dataMode] });
        void qc.invalidateQueries({ queryKey: ["alerts", dataMode] });
      } catch {
        // local ack still silences alarm cleanly
      }
    },
    [broadcast, dataMode, qc],
  );

  const snoozeAlert = useCallback(
    async (id: number, minutes: number) => {
      setLocalAcked((s) => ({ ...s, [id]: true }));
      stopCriticalAlarmLoop();
      broadcast({ type: "ack", id });
      try {
        await apiFetch(`/v1/alerts/${id}/snooze`, {
          method: "POST",
          dataMode,
          body: JSON.stringify({ minutes }),
        });
        void qc.invalidateQueries({ queryKey: ["alarm-poll", dataMode] });
        void qc.invalidateQueries({ queryKey: ["alerts", dataMode] });
      } catch {
        // ignore
      }
    },
    [broadcast, dataMode, qc],
  );

  const muteAllOneHour = useCallback(() => {
    const until = Date.now() + 60 * 60_000;
    setMutedUntil(until);
    localStorage.setItem("defi_alarm_muted_until", String(until));
    stopCriticalAlarmLoop();
    broadcast({ type: "mute", until });
    pushToast("info", "All alarm sounds muted for 1 hour.", dataMode);
  }, [broadcast, dataMode, pushToast]);

  return (
    <AlarmContext.Provider
      value={{
        soundEnabled,
        audioBlocked,
        volume,
        mutedUntil,
        escalationMinutes,
        activeAlerts,
        criticalAlert,
        modalDismissed,
        toasts,
        enableSound,
        toggleSound,
        setVolume,
        setEscalationMinutes,
        testAlarm,
        acknowledgeAlert,
        snoozeAlert,
        muteAllOneHour,
        dismissModal: () => {
          setModalDismissed(true);
          stopCriticalAlarmLoop();
        },
        dismissToast: (id) => setToasts((prev) => prev.filter((t) => t.id !== id)),
      }}
    >
      {children}
    </AlarmContext.Provider>
  );
}

export function useAlarm() {
  return useContext(AlarmContext);
}

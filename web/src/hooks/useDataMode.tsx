import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { MODE_I18N, type LangCode, type ModeStrings } from "../content/i18n";
import { apiFetch, getDataMode, setStoredDataMode, type DataMode } from "../lib/api";

export interface ModeDetail {
  available: boolean;
  reason: string | null;
  last_updated: string | null;
  freshness_seconds: number | null;
  stale: boolean;
  latest_block?: number;
  indexed_block?: number;
  block_lag?: number;
  bootstrap_status?: string;
  bootstrap_progress_pct?: number;
  position_count: number;
}

export interface ModeStatusResponse {
  as_of: string;
  data_freshness_seconds: number;
  data_source: DataMode;
  default_mode: DataMode;
  active_mode: DataMode;
  live: ModeDetail;
  demo: ModeDetail;
}

interface DataModeContextValue {
  dataMode: DataMode;
  setDataMode: (next: DataMode) => void;
  toggleDataMode: () => void;
  modeStatus: ModeStatusResponse | undefined;
  isLiveAvailable: boolean;
  liveUnavailableReason: string | null;
  toastMessage: string | null;
  clearToast: () => void;
  lang: LangCode;
  setLang: (lang: LangCode) => void;
  t: ModeStrings;
}

const DataModeContext = createContext<DataModeContextValue>({
  dataMode: "live",
  setDataMode: () => {},
  toggleDataMode: () => {},
  modeStatus: undefined,
  isLiveAvailable: true,
  liveUnavailableReason: null,
  toastMessage: null,
  clearToast: () => {},
  lang: "en",
  setLang: () => {},
  t: MODE_I18N.en,
});

export function DataModeProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [dataMode, setDataModeState] = useState<DataMode>(() => getDataMode());
  const [toastMessage, setToastMessage] = useState<string | null>(null);
  const [lang, setLangState] = useState<LangCode>(() =>
    localStorage.getItem("defi_risk_lang") === "hi" ? "hi" : "en",
  );
  const t = MODE_I18N[lang];

  const modeStatusQ = useQuery({
    queryKey: ["mode-status"],
    queryFn: () => apiFetch<ModeStatusResponse>("/v1/mode/status"),
    refetchInterval: 10_000,
    retry: 1,
  });

  const isLiveAvailable = modeStatusQ.data ? modeStatusQ.data.live.available : true;
  const liveUnavailableReason = modeStatusQ.data?.live.reason ?? null;

  const setLang = useCallback((next: LangCode) => {
    localStorage.setItem("defi_risk_lang", next);
    setLangState(next);
  }, []);

  const setDataMode = useCallback(
    (next: DataMode) => {
      if (next === "live" && modeStatusQ.data && !modeStatusQ.data.live.available) {
        return;
      }
      setStoredDataMode(next);
      setDataModeState(next);
      if (typeof window !== "undefined") {
        const url = new URL(window.location.href);
        url.searchParams.set("mode", next);
        window.history.replaceState({}, "", url.toString());
      }
      setToastMessage(next === "demo" ? MODE_I18N[lang].switchedToDemo : MODE_I18N[lang].switchedToLive);
      void queryClient.invalidateQueries();
    },
    [lang, modeStatusQ.data, queryClient],
  );

  const toggleDataMode = useCallback(() => {
    if (dataMode === "live") {
      setDataMode("demo");
    } else if (isLiveAvailable) {
      setDataMode("live");
    }
  }, [dataMode, isLiveAvailable, setDataMode]);

  // Global Alt+D keyboard shortcut to toggle Live <-> Demo
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.altKey && (e.key === "d" || e.key === "D")) {
        e.preventDefault();
        toggleDataMode();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [toggleDataMode]);

  // Auto-dismiss toast after 2.8s
  useEffect(() => {
    if (!toastMessage) return;
    const timer = setTimeout(() => setToastMessage(null), 2800);
    return () => clearTimeout(timer);
  }, [toastMessage]);

  return (
    <DataModeContext.Provider
      value={{
        dataMode,
        setDataMode,
        toggleDataMode,
        modeStatus: modeStatusQ.data,
        isLiveAvailable,
        liveUnavailableReason,
        toastMessage,
        clearToast: () => setToastMessage(null),
        lang,
        setLang,
        t,
      }}
    >
      {children}
    </DataModeContext.Provider>
  );
}

export function useDataMode() {
  return useContext(DataModeContext);
}

export type LangCode = "en" | "hi";

export interface ModeStrings {
  liveLabel: string;
  demoLabel: string;
  sampleSubline: string;
  switchedToDemo: string;
  switchedToLive: string;
  switchToDemo: string;
  switchToLive: string;
  simulateCrash: string;
  resetDemo: string;
  demoTour: string;
  notFoundInDemo: string;
  notFoundInLive: string;
  syncingLive: string;
  liveUnavailable: string;
}

export const MODE_I18N: Record<LangCode, ModeStrings> = {
  en: {
    liveLabel: "Live",
    demoLabel: "Demo",
    sampleSubline: "Sample data • not real",
    switchedToDemo: "Switched to Demo data",
    switchedToLive: "Switched to Live data",
    switchToDemo: "Switch to Demo",
    switchToLive: "Switch to Live",
    simulateCrash: "Simulate market crash",
    resetDemo: "Reset demo",
    demoTour: "Demo tour",
    notFoundInDemo: "Not found in Demo data",
    notFoundInLive: "Not found in Live data",
    syncingLive: "Syncing live data…",
    liveUnavailable: "Live mode unavailable",
  },
  hi: {
    liveLabel: "लाइव",
    demoLabel: "डेमो",
    sampleSubline: "सैंपल डेटा • वास्तविक नहीं",
    switchedToDemo: "डेमो डेटा पर स्विच किया गया",
    switchedToLive: "लाइव डेटा पर स्विच किया गया",
    switchToDemo: "डेमो पर जाएं",
    switchToLive: "लाइव पर जाएं",
    simulateCrash: "मार्केट क्रैश सिमुलेट करें",
    resetDemo: "डेमो रीसेट करें",
    demoTour: "डेमो टूर",
    notFoundInDemo: "डेमो डेटा में नहीं मिला",
    notFoundInLive: "लाइव डेटा में नहीं मिला",
    syncingLive: "लाइव डेटा सिंक हो रहा है…",
    liveUnavailable: "लाइव मोड उपलब्ध नहीं है",
  },
};

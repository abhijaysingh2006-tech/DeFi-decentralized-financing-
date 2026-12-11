import { useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  Bell,
  BookOpen,
  Command,
  Compass,
  Flame,
  FlaskConical,
  GraduationCap,
  LayoutDashboard,
  MessageSquare,
  Moon,
  Radio,
  RotateCcw,
  Search,
  Server,
  Settings,
  ShieldAlert,
  Sun,
  Volume2,
  VolumeX,
  Zap,
} from "lucide-react";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, NavLink, useNavigate } from "react-router-dom";
import { useAlarm } from "../hooks/useAlarm";
import { useDataMode } from "../hooks/useDataMode";
import { useRiskStream } from "../hooks/useRiskStream";
import { useUserMode } from "../hooks/useUserMode";
import { apiFetch } from "../lib/api";
import { AlarmOverlay } from "./AlarmOverlay";
import { CopilotDrawer } from "./CopilotDrawer";
import { GlossaryDrawer } from "./GlossaryDrawer";
import { GuidedTour } from "./GuidedTour";

interface LayoutProps {
  children: ReactNode;
}

const NAV_ITEMS = [
  { to: "/", label: "Overview", icon: LayoutDashboard },
  { to: "/protocols/aave_v3", label: "Protocols", icon: ShieldAlert },
  { to: "/simulator", label: "Cascade Simulator", icon: Flame },
  { to: "/oracles", label: "Oracle Monitor", icon: Radio },
  { to: "/alerts", label: "Alerts", icon: Bell },
  { to: "/learn", label: "Learn", icon: GraduationCap },
  { to: "/copilot", label: "Copilot", icon: MessageSquare },
  { to: "/status", label: "Status", icon: Server },
  { to: "/settings", label: "Settings", icon: Settings },
];

export function Layout({ children }: LayoutProps) {
  const queryClient = useQueryClient();
  const {
    dataMode,
    setDataMode,
    modeStatus,
    isLiveAvailable,
    liveUnavailableReason,
    toastMessage,
    clearToast,
    lang,
    setLang,
    t,
  } = useDataMode();
  const { connected, lastEventAt } = useRiskStream(dataMode);
  const { soundEnabled, audioBlocked, activeAlerts, toggleSound, testAlarm } = useAlarm();
  const { mode, setMode } = useUserMode();
  const [search, setSearch] = useState("");
  const [glossaryOpen, setGlossaryOpen] = useState(false);
  const [copilotOpen, setCopilotOpen] = useState(false);
  const [tourOpen, setTourOpen] = useState(() => !localStorage.getItem("defi_risk_tour_done"));
  const [cmdOpen, setCmdOpen] = useState(false);
  const [presenterBusy, setPresenterBusy] = useState(false);
  const [dark, setDark] = useState(() => localStorage.getItem("defi_risk_theme") === "dark");
  const navigate = useNavigate();

  const liveInfo = modeStatus?.live;
  const isBootstrapping = dataMode === "live" && liveInfo?.bootstrap_status === "bootstrapping";
  const liveStaleOrDown = dataMode === "live" && (!isLiveAvailable || Boolean(liveInfo?.stale));
  const secAgo = Math.max(0, Math.round((Date.now() - lastEventAt.getTime()) / 1000));
  const isStale = secAgo > 60 && !connected;

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCmdOpen((o) => !o);
      } else if (e.key === "Escape") {
        setCmdOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const toggleTheme = () => {
    setDark((d) => {
      const next = !d;
      document.documentElement.classList.toggle("dark", next);
      localStorage.setItem("defi_risk_theme", next ? "dark" : "light");
      return next;
    });
  };

  const handleSearch = (e: FormEvent) => {
    e.preventDefault();
    const q = search.trim();
    if (!q) return;
    if (q.startsWith("0x")) {
      navigate(`/wallets/1/aave_v3/${q}`);
    } else {
      navigate(`/protocols/${q.toLowerCase()}`);
    }
    setSearch("");
  };

  const handleSimulateCrash = async () => {
    setPresenterBusy(true);
    try {
      await apiFetch("/v1/demo/crash", {
        method: "POST",
        dataMode: "demo",
        body: JSON.stringify({ scenario: "instant_crash" }),
      });
      await queryClient.invalidateQueries();
    } finally {
      setPresenterBusy(false);
    }
  };

  const handleResetDemo = async () => {
    setPresenterBusy(true);
    try {
      await apiFetch("/v1/demo/reset", { method: "POST", dataMode: "demo" });
      await queryClient.invalidateQueries();
    } finally {
      setPresenterBusy(false);
    }
  };

  const liveSubline = liveInfo?.latest_block
    ? `Block ${liveInfo.latest_block.toLocaleString()} • ${liveInfo.block_lag ?? 0} behind • updated ${Math.round(liveInfo.freshness_seconds ?? secAgo)}s ago`
    : "Ethereum mainnet • real data";

  return (
    <div
      className={`flex min-h-screen flex-col border-t-4 bg-slate-50 text-slate-900 transition-colors duration-200 dark:bg-slate-950 dark:text-slate-100 ${
        dataMode === "live" ? "border-t-emerald-500" : "border-t-amber-500"
      }`}
    >
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-indigo-600 focus:px-3 focus:py-2 focus:text-xs focus:font-semibold focus:text-white"
      >
        Skip to main content
      </a>

      {/* Accessible aria-live announcement */}
      <div className="sr-only" aria-live="polite">
        {toastMessage ?? ""}
      </div>

      {/* Toast notification on switch */}
      {toastMessage && (
        <div
          role="status"
          className={`fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-xl border px-4 py-2.5 text-sm font-semibold shadow-lg transition-all ${
            dataMode === "live"
              ? "border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950 dark:text-emerald-200"
              : "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-200"
          }`}
        >
          <span
            className={`h-2.5 w-2.5 rounded-full ${dataMode === "live" ? "bg-emerald-500" : "bg-amber-500"}`}
          />
          <span>{toastMessage}</span>
          <button
            type="button"
            onClick={clearToast}
            aria-label="Dismiss notification"
            className="ml-2 rounded px-1 text-xs opacity-70 hover:opacity-100"
          >
            ×
          </button>
        </div>
      )}

      {/* Top Bar */}
      <header className="sticky top-0 z-30 border-b border-slate-200/90 bg-white/95 backdrop-blur dark:border-slate-800 dark:bg-slate-900/95">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-2.5">
          <div className="flex flex-wrap items-center gap-3">
            <Link to="/" className="flex items-center gap-2 font-bold text-slate-900 dark:text-white">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white shadow-sm">
                <Activity className="h-4 w-4" />
              </span>
              <span className="text-lg tracking-tight">DeFi Risk Engine</span>
            </Link>

            {/* Segmented [ Live | Demo ] Toggle */}
            <div className="flex flex-col">
              <div
                role="radiogroup"
                aria-label="Data mode"
                className="inline-flex rounded-xl border border-slate-200 bg-slate-100 p-0.5 dark:border-slate-700 dark:bg-slate-800"
              >
                <button
                  type="button"
                  role="radio"
                  aria-checked={dataMode === "live"}
                  disabled={!isLiveAvailable}
                  title={isLiveAvailable ? "Switch to Live Ethereum mainnet data (Alt+D)" : liveUnavailableReason ?? t.liveUnavailable}
                  onClick={() => setDataMode("live")}
                  className={`inline-flex min-h-[44px] items-center gap-1.5 rounded-lg px-3 py-1 text-xs font-semibold transition-all duration-150 disabled:cursor-not-allowed disabled:opacity-50 ${
                    dataMode === "live"
                      ? "bg-white text-emerald-700 shadow-sm dark:bg-slate-900 dark:text-emerald-300"
                      : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white"
                  }`}
                >
                  <span className={`h-2 w-2 rounded-full ${dataMode === "live" ? "bg-emerald-500 animate-pulse" : "bg-emerald-500/50"}`} />
                  <Radio className="h-3.5 w-3.5" />
                  <span>{t.liveLabel}</span>
                </button>
                <button
                  type="button"
                  role="radio"
                  aria-checked={dataMode === "demo"}
                  title="Switch to Demo sample data (Alt+D)"
                  onClick={() => setDataMode("demo")}
                  className={`inline-flex min-h-[44px] items-center gap-1.5 rounded-lg px-3 py-1 text-xs font-semibold transition-all duration-150 ${
                    dataMode === "demo"
                      ? "bg-white text-amber-700 shadow-sm dark:bg-slate-900 dark:text-amber-300"
                      : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white"
                  }`}
                >
                  <span className="h-2 w-2 rounded-full bg-amber-500" />
                  <FlaskConical className="h-3.5 w-3.5" />
                  <span>{t.demoLabel}</span>
                </button>
              </div>
              <span className="mt-0.5 px-1 text-[11px] font-medium tabular-nums text-slate-500 dark:text-slate-400">
                {dataMode === "live" ? liveSubline : t.sampleSubline}
              </span>
            </div>
          </div>

          <form onSubmit={handleSearch} className="relative flex-1 max-w-xs">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search wallet (0x...) or protocol"
              aria-label="Search wallet or protocol"
              className="w-full rounded-lg border border-slate-200 bg-slate-50 py-1.5 pl-9 pr-3 text-sm focus:border-indigo-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800"
            />
          </form>

          <div className="flex flex-wrap items-center gap-2">
            {/* Demo-only presenter actions (hidden in Live mode) */}
            {dataMode === "demo" && (
              <>
                <button
                  type="button"
                  disabled={presenterBusy}
                  onClick={() => void handleSimulateCrash()}
                  className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
                >
                  <Zap className="h-3.5 w-3.5" /> {t.simulateCrash}
                </button>
                <button
                  type="button"
                  disabled={presenterBusy}
                  onClick={() => void handleResetDemo()}
                  className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-800 hover:bg-amber-100 disabled:opacity-50 dark:border-amber-800 dark:bg-amber-950/60 dark:text-amber-200"
                >
                  <RotateCcw className="h-3.5 w-3.5" /> {t.resetDemo}
                </button>
                <button
                  type="button"
                  onClick={() => setTourOpen(true)}
                  className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
                >
                  <Compass className="h-3.5 w-3.5" /> {t.demoTour}
                </button>
              </>
            )}

            {/* Beginner / Advanced Toggle */}
            <div
              className="inline-flex rounded-lg border border-slate-200 bg-slate-100 p-0.5 text-xs dark:border-slate-700 dark:bg-slate-800"
              role="group"
              aria-label="Experience level"
            >
              <button
                type="button"
                onClick={() => setMode("beginner")}
                className={`rounded-md px-2.5 py-1 font-semibold transition ${
                  mode === "beginner"
                    ? "bg-white text-slate-900 shadow-sm dark:bg-slate-900 dark:text-white"
                    : "text-slate-600 dark:text-slate-400"
                }`}
              >
                Beginner
              </button>
              <button
                type="button"
                onClick={() => setMode("advanced")}
                className={`rounded-md px-2.5 py-1 font-semibold transition ${
                  mode === "advanced"
                    ? "bg-white text-slate-900 shadow-sm dark:bg-slate-900 dark:text-white"
                    : "text-slate-600 dark:text-slate-400"
                }`}
              >
                Advanced
              </button>
            </div>

            <button
              type="button"
              onClick={() => void toggleSound()}
              title={
                audioBlocked
                  ? "Visual-only fallback (browser blocked audio)"
                  : soundEnabled
                    ? "Alarm sound enabled (click to mute)"
                    : "Enable alarm sound"
              }
              aria-label={soundEnabled ? "Alarm sound on" : "Enable alarm sound"}
              className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
                soundEnabled && !audioBlocked
                  ? "border-emerald-300 bg-emerald-50 text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/50 dark:text-emerald-300"
                  : "border-slate-200 text-slate-600 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
              }`}
            >
              {soundEnabled && !audioBlocked ? <Volume2 className="h-3.5 w-3.5" /> : <VolumeX className="h-3.5 w-3.5" />}
              <span className="hidden sm:inline">{soundEnabled ? "Sound On" : "Enable alarm sound"}</span>
              {activeAlerts.length > 0 && (
                <span className="ml-0.5 rounded-full bg-rose-600 px-1.5 text-[10px] font-bold text-white">
                  {activeAlerts.length}
                </span>
              )}
            </button>
            <button
              type="button"
              onClick={() => void testAlarm()}
              className="hidden md:inline-flex items-center rounded-lg border border-slate-200 px-2 py-1.5 text-xs font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
            >
              Test alarm
            </button>

            <button
              type="button"
              onClick={() => setCopilotOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              <MessageSquare className="h-4 w-4" /> Ask Copilot
            </button>
            <button
              type="button"
              onClick={() => setGlossaryOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
            >
              <BookOpen className="h-4 w-4" /> Glossary
            </button>
            <button
              type="button"
              onClick={() => setCmdOpen(true)}
              title="Command palette & shortcuts (Ctrl+K, Alt+D)"
              aria-label="Open command palette and shortcuts"
              className="rounded-lg border border-slate-200 p-1.5 hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
            >
              <Command className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={() => setLang(lang === "en" ? "hi" : "en")}
              title="Toggle English / Hindi"
              className="rounded-lg border border-slate-200 px-2 py-1 text-xs font-semibold hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
            >
              {lang === "en" ? "EN" : "हि"}
            </button>
            <button
              type="button"
              onClick={toggleTheme}
              className="rounded-lg border border-slate-200 p-1.5 hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
              aria-label="Toggle light/dark mode"
            >
              {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </div>
        </div>

        {/* Navigation */}
        <nav className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-4 pb-2" aria-label="Primary">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) =>
                `inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                  isActive
                    ? "bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300"
                    : "text-slate-600 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
                }`
              }
            >
              <Icon className="h-4 w-4" />
              {label}
            </NavLink>
          ))}
        </nav>
      </header>

      {isBootstrapping && (
        <div className="border-b border-indigo-200 bg-indigo-50 px-4 py-2 text-center text-xs font-medium text-indigo-900 dark:border-indigo-900 dark:bg-indigo-950/60 dark:text-indigo-200">
          {t.syncingLive} {liveInfo?.bootstrap_progress_pct ?? 0}% (bootstrapping positions)
        </div>
      )}

      {(liveStaleOrDown || isStale) && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-center gap-3 border-b border-amber-200 bg-amber-50 px-4 py-2 text-xs font-medium text-amber-900 dark:border-amber-900 dark:bg-amber-950/60 dark:text-amber-200"
        >
          <span>
            <AlertTriangle className="mr-1 inline h-4 w-4" />
            {!isLiveAvailable
              ? `${t.liveUnavailable}: ${liveUnavailableReason ?? "RPC unreachable"}.`
              : liveInfo?.stale
                ? `Live data was updated ${Math.round(liveInfo.freshness_seconds ?? 0)}s ago (>60s).`
                : `Data freshness warning: latest stream update was ${secAgo}s ago.`}
          </span>
          {dataMode === "live" && (
            <button
              type="button"
              onClick={() => setDataMode("demo")}
              className="rounded-md bg-amber-600 px-2.5 py-1 font-semibold text-white hover:bg-amber-700"
            >
              {t.switchToDemo}
            </button>
          )}
        </div>
      )}

      <main id="main-content" className="mx-auto w-full max-w-7xl flex-1 px-4 py-6">
        {children}
      </main>

      <footer className="border-t border-slate-200 bg-white py-4 text-center text-xs text-slate-500 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400">
        Risk analytics only. Not financial advice. • Active view:{" "}
        <strong>{dataMode === "live" ? "Live (Ethereum Mainnet)" : "Demo (Sample Data)"}</strong> • Shortcut:{" "}
        <kbd className="rounded border px-1 py-0.5 font-mono text-[10px]">Alt+D</kbd>
      </footer>

      {/* Command Palette & Shortcut Cheat Sheet */}
      {cmdOpen && (
        <div
          className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 p-4 pt-20"
          role="dialog"
          aria-modal="true"
          aria-label="Command palette"
          onClick={() => setCmdOpen(false)}
        >
          <div
            className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-5 shadow-2xl dark:border-slate-800 dark:bg-slate-900"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-3 flex items-center justify-between">
              <h3 className="text-base font-bold">Command Palette & Shortcuts</h3>
              <button
                type="button"
                onClick={() => setCmdOpen(false)}
                className="rounded px-2 py-0.5 text-xs text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                Esc
              </button>
            </div>
            <div className="space-y-2 text-sm">
              <button
                type="button"
                onClick={() => {
                  setDataMode("demo");
                  setCmdOpen(false);
                }}
                className="flex w-full items-center justify-between rounded-lg border border-slate-200 px-3 py-2 text-left hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-800"
              >
                <span>Switch to Demo data</span>
                <kbd className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs dark:bg-slate-800">Alt+D</kbd>
              </button>
              <button
                type="button"
                disabled={!isLiveAvailable}
                onClick={() => {
                  setDataMode("live");
                  setCmdOpen(false);
                }}
                className="flex w-full items-center justify-between rounded-lg border border-slate-200 px-3 py-2 text-left hover:bg-slate-50 disabled:opacity-50 dark:border-slate-800 dark:hover:bg-slate-800"
              >
                <span>Switch to Live data</span>
                <kbd className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs dark:bg-slate-800">Alt+D</kbd>
              </button>
              <div className="pt-2 text-xs text-slate-500 dark:text-slate-400">
                <div>• <strong>Alt+D</strong> — Toggle Live / Demo view</div>
                <div>• <strong>Ctrl+K</strong> — Open this command palette</div>
              </div>
            </div>
          </div>
        </div>
      )}

      <AlarmOverlay />
      <GlossaryDrawer open={glossaryOpen} onClose={() => setGlossaryOpen(false)} />
      <GuidedTour open={tourOpen} onClose={() => setTourOpen(false)} />
      <CopilotDrawer open={copilotOpen} onOpenChange={setCopilotOpen} />
    </div>
  );
}

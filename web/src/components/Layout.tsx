import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  Bell,
  BookOpen,
  Compass,
  Flame,
  GraduationCap,
  LayoutDashboard,
  MessageSquare,
  Moon,
  Radio,
  Search,
  Server,
  Settings,
  ShieldAlert,
  Sun,
} from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";
import { Link, NavLink, useNavigate } from "react-router-dom";
import { useRiskStream } from "../hooks/useRiskStream";
import { useUserMode } from "../hooks/useUserMode";
import { apiFetch } from "../lib/api";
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
  const { connected, lastEventAt } = useRiskStream();
  const { mode, setMode } = useUserMode();
  const [search, setSearch] = useState("");
  const [glossaryOpen, setGlossaryOpen] = useState(false);
  const [copilotOpen, setCopilotOpen] = useState(false);
  const [tourOpen, setTourOpen] = useState(() => !localStorage.getItem("defi_risk_tour_done"));
  const [dark, setDark] = useState(() => localStorage.getItem("defi_risk_theme") === "dark");
  const navigate = useNavigate();

  const statusQ = useQuery({
    queryKey: ["live-status-bar"],
    queryFn: () =>
      apiFetch<{
        data_mode: string;
        latest_block: number;
        block_lag: number;
        bootstrap: { status: string; progressPct: number };
      }>("/v1/status"),
    refetchInterval: 10_000,
    retry: 1,
  });

  const dataMode = statusQ.data?.data_mode ?? "demo";
  const feedDown = statusQ.isError;
  const isBootstrapping = dataMode === "live" && statusQ.data?.bootstrap?.status === "bootstrapping";
  const secAgo = Math.max(0, Math.round((Date.now() - lastEventAt.getTime()) / 1000));
  const isStale = secAgo > 60 && !connected;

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

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-indigo-600 focus:px-3 focus:py-2 focus:text-xs focus:font-semibold focus:text-white"
      >
        Skip to main content
      </a>
      {/* Top Bar */}
      <header className="sticky top-0 z-30 border-b border-slate-200/90 bg-white/95 backdrop-blur dark:border-slate-800 dark:bg-slate-900/95">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-3">
            <Link to="/" className="flex items-center gap-2 font-bold text-slate-900 dark:text-white">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white shadow-sm">
                <Activity className="h-4 w-4" />
              </span>
              <span className="text-lg tracking-tight">DeFi Risk Engine</span>
            </Link>
            {/* Persistent Mode Badge: Demo data (amber) or Live (green) */}
            <span
              className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-semibold tabular-nums ${
                dataMode === "live"
                  ? "border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                  : "border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-300"
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  dataMode === "live" ? "bg-emerald-500 animate-pulse" : "bg-amber-500"
                }`}
              />
              {dataMode === "live"
                ? `Live${statusQ.data?.latest_block ? ` • Block ${statusQ.data.latest_block.toLocaleString()} • ${statusQ.data.block_lag} behind` : ""}`
                : "Demo data"}
            </span>
          </div>

          <form onSubmit={handleSearch} className="relative flex-1 max-w-sm">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search wallet (0x...) or protocol (aave_v3)"
              aria-label="Search wallet or protocol"
              className="w-full rounded-lg border border-slate-200 bg-slate-50 py-1.5 pl-9 pr-3 text-sm focus:border-indigo-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800"
            />
          </form>

          <div className="flex flex-wrap items-center gap-2">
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
              onClick={() => setCopilotOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              <MessageSquare className="h-4 w-4" /> Ask Copilot
            </button>
            <button
              type="button"
              onClick={() => setGlossaryOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
            >
              <BookOpen className="h-4 w-4" /> Glossary
            </button>
            <button
              type="button"
              onClick={() => setTourOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
            >
              <Compass className="h-4 w-4" /> Tour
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
          Syncing live data… {statusQ.data?.bootstrap.progressPct ?? 0}% (bootstrapping positions)
        </div>
      )}

      {(feedDown || isStale) && (
        <div
          role="alert"
          className="border-b border-amber-200 bg-amber-50 px-4 py-2 text-center text-xs font-medium text-amber-900 dark:border-amber-900 dark:bg-amber-950/60 dark:text-amber-200"
        >
          <AlertTriangle className="mr-1 inline h-4 w-4" />
          {feedDown
            ? "Data feed connection is currently down. Attempting to reconnect..."
            : `Data freshness warning: latest live stream update was ${secAgo}s ago.`}
        </div>
      )}

      <main id="main-content" className="mx-auto w-full max-w-7xl flex-1 px-4 py-6">{children}</main>

      <footer className="border-t border-slate-200 bg-white py-4 text-center text-xs text-slate-500 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400">
        Risk analytics only. Not financial advice.
      </footer>

      <GlossaryDrawer open={glossaryOpen} onClose={() => setGlossaryOpen(false)} />
      <GuidedTour open={tourOpen} onClose={() => setTourOpen(false)} />
      <CopilotDrawer open={copilotOpen} onOpenChange={setCopilotOpen} />
    </div>
  );
}

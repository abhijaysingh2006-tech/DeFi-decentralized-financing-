import { Check, ChevronDown, ChevronRight, ExternalLink, RotateCcw, Send, Sparkles, Square, X } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { GLOSSARY } from "../content/glossary";
import { useDataMode } from "../hooks/useDataMode";
import { useUserMode } from "../hooks/useUserMode";
import { getApiKey } from "../lib/api";
import { StatusBadge } from "./StatusBadge";
import { Term } from "./Term";

const AGENT_BASE = import.meta.env.VITE_AGENT_BASE_URL ?? "http://localhost:8001";

interface ToolTrace {
  tool: string;
  args: Record<string, unknown>;
  data_source?: string;
  as_of?: string;
  data_freshness_seconds?: number;
  error?: string;
}

interface RichBlock {
  type: "status_summary" | "cascade_chart" | "table" | "chart";
  chart_type?: "line" | "bar" | "area" | "donut";
  title: string;
  x_label?: string;
  y_label?: string;
  unit?: string;
  status?: string;
  metrics?: Array<{ label: string; value: string }>;
  data?: Array<Record<string, unknown>>;
  headers?: string[];
  columns?: string[];
  rows?: unknown[][];
  link?: { label: string; to: string };
}

interface ProposedAction {
  action_type: string;
  title: string;
  description: string;
  endpoint: string;
  method: string;
  payload: Record<string, unknown>;
  state?: "pending" | "confirmed" | "cancelled";
}

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  provider?: string;
  engine?: string;
  data_source?: string;
  tool_traces?: ToolTrace[];
  rich_blocks?: RichBlock[];
  proposed_action?: ProposedAction | null;
}

function getSuggestedQuestions(pathname: string): string[] {
  if (pathname.startsWith("/wallets")) {
    return [
      "How close is this wallet to liquidation?",
      "What happens if ETH drops 25%?",
      "What is Health Factor?",
      "Are there any active alerts?",
      "Which protocol is riskiest right now?",
      "Simulate a market crash in demo mode",
    ];
  }
  if (pathname.startsWith("/simulator")) {
    return [
      "What happens if ETH drops 25%?",
      "What happens if ETH drops 45%?",
      "What is Bad Debt?",
      "What is Slippage?",
      "Is the market safe right now?",
      "Create an alert rule when HF < 1.15",
    ];
  }
  if (pathname.startsWith("/oracles")) {
    return [
      "Are any oracle feeds stale or diverging?",
      "What is TWAP?",
      "What is an Oracle?",
      "What changed in the last 24h?",
      "Is the market safe right now?",
      "Are there any active alerts?",
    ];
  }
  if (pathname.startsWith("/protocols")) {
    return [
      "Why is Aave's risk score what it is?",
      "Explain MakerDAO's composite score",
      "What is Utilization?",
      "What is a Whale?",
      "What happens if ETH drops 20%?",
      "Create an alert rule when HF < 1.15",
    ];
  }
  return [
    "Is the market safe right now?",
    "What changed in the last 24h?",
    "Which protocol is riskiest and why?",
    "What happens if ETH drops 25%?",
    "Are any oracle feeds stale?",
    "Create an alert rule when HF < 1.15",
  ];
}

const TERM_REGEX = /\b(Health Factor|Liquidation|Bad Debt|Oracle|LTV|Utilization|Slippage|TWAP|Whale)\b/gi;
const TERM_MAP: Record<string, string> = {
  "health factor": "health-factor",
  liquidation: "liquidation",
  "bad debt": "bad-debt",
  oracle: "oracle",
  ltv: "ltv",
  utilization: "utilization",
  slippage: "slippage",
  twap: "twap",
  whale: "whale",
};

function renderWithGlossaryTerms(text: string): ReactNode[] {
  const parts = text.split(TERM_REGEX);
  return parts.map((part, idx) => {
    const key = TERM_MAP[part.toLowerCase()];
    if (key && GLOSSARY[key]) {
      return (
        <Term key={idx} id={key}>
          {part}
        </Term>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

function renderFormattedText(text: string): ReactNode {
  return text.split("\n").map((line, i) => {
    const boldParts = line.split(/(\*\*[^*]+\*\*)/g);
    return (
      <p key={i} className={i > 0 ? "mt-1.5" : ""}>
        {boldParts.map((seg, j) => {
          if (seg.startsWith("**") && seg.endsWith("**")) {
            return <strong key={j}>{renderWithGlossaryTerms(seg.slice(2, -2))}</strong>;
          }
          return <span key={j}>{renderWithGlossaryTerms(seg)}</span>;
        })}
      </p>
    );
  });
}

export function CopilotChat({
  inputRef,
  compact = false,
}: {
  inputRef?: React.RefObject<HTMLInputElement>;
  compact?: boolean;
}) {
  const location = useLocation();
  const { dataMode, lang } = useDataMode();
  const { isAdvanced } = useUserMode();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [statusText, setStatusText] = useState<string | null>(null);
  const [lastQuestion, setLastQuestion] = useState<string | null>(null);
  const [engineBadge, setEngineBadge] = useState<string>("AI mode");
  const [convId] = useState(() => `conv-${Date.now()}`);
  const [openWorkIds, setOpenWorkIds] = useState<Record<string, boolean>>({});
  const bottomRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const prevModeRef = useRef(dataMode);

  useEffect(() => {
    fetch(`${AGENT_BASE}/v1/agent/health`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d: { engine?: string; llm_provider?: string; preflight?: { ok?: boolean } } | null) => {
        if (!d) return;
        if (d.engine === "llm" && d.preflight?.ok !== false) {
          setEngineBadge(`AI mode: ${d.llm_provider ?? "gemini"}`);
        } else {
          setEngineBadge("Basic mode");
        }
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (prevModeRef.current !== dataMode) {
      prevModeRef.current = dataMode;
      setMessages((prev) =>
        prev.length > 0
          ? [
              ...prev,
              {
                id: `mode-${Date.now()}`,
                role: "assistant",
                content: `Now using **${dataMode === "demo" ? "Demo" : "Live"} data**. Subsequent answers will read from ${dataMode} mode.`,
              },
            ]
          : prev,
      );
    }
  }, [dataMode]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView?.({ behavior: "smooth" });
  }, [messages, streaming]);

  const sendMessage = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || streaming) return;

    const userMsg: ChatMessage = { id: `u-${Date.now()}`, role: "user", content: trimmed, data_source: dataMode };
    const assistantId = `a-${Date.now()}`;
    setLastQuestion(trimmed);
    setStatusText(lang === "hi" ? "डेटा जांचा जा रहा है..." : "Checking risk data...");
    setMessages((prev) => [...prev, userMsg, { id: assistantId, role: "assistant", content: "", data_source: dataMode }]);
    setInput("");
    setStreaming(true);
    const controller = new AbortController();
    abortRef.current = controller;

    const pathParts = location.pathname.split("/").filter(Boolean);
    const pageContext: Record<string, string> = { path: location.pathname };
    if (pathParts[0] === "protocols" && pathParts[1]) pageContext.protocol_id = pathParts[1];
    if (pathParts[0] === "wallets" && pathParts[3]) pageContext.wallet = pathParts[3];

    try {
      const resp = await fetch(`${AGENT_BASE}/v1/agent/chat`, {
        method: "POST",
        signal: controller.signal,
        headers: {
          "Content-Type": "application/json",
          "X-API-Key": getApiKey(),
          "X-Data-Mode": dataMode,
        },
        body: JSON.stringify({
          conversation_id: convId,
          message: trimmed,
          page_context: pageContext,
          language: lang,
          user_level: isAdvanced ? "advanced" : "beginner",
          data_mode: dataMode,
        }),
      });
      if (!resp.ok || !resp.body) {
        throw new Error(`Agent returned ${resp.status}`);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
        const events = buffer.split("\n\n");
        buffer = events.pop() ?? "";

        for (const ev of events) {
          const lines = ev.split("\n");
          let evType = "message";
          let evData = "";
          for (const l of lines) {
            if (l.startsWith("event:")) evType = l.slice(6).trim();
            if (l.startsWith("data:")) evData += l.slice(5).trim();
          }
          if (!evData) continue;
          const parsed = JSON.parse(evData) as Record<string, unknown>;

          if (evType === "status") {
            setStatusText(String(parsed.text ?? ""));
            continue;
          }

          setMessages((prev) =>
            prev.map((m) => {
              if (m.id !== assistantId) return m;
              if (evType === "token") return { ...m, content: m.content + String(parsed.text ?? "") };
              if (evType === "tool_traces") return { ...m, tool_traces: parsed as unknown as ToolTrace[] };
              if (evType === "rich_blocks") return { ...m, rich_blocks: parsed as unknown as RichBlock[] };
              if (evType === "proposed_action") {
                return {
                  ...m,
                  proposed_action: { ...(parsed as unknown as ProposedAction), state: "pending" },
                };
              }
              if (evType === "done") {
                const prov = String(parsed.provider ?? "offline");
                const eng = String(parsed.engine ?? (prov === "offline" ? "rules" : "llm"));
                setEngineBadge(eng === "llm" && prov !== "offline" ? `AI mode: ${prov}` : "Basic mode");
                return {
                  ...m,
                  provider: prov,
                  engine: eng,
                  data_source: String(parsed.data_source ?? dataMode),
                };
              }
              return m;
            }),
          );
        }
      }
    } catch (err) {
      if ((err as { name?: string })?.name === "AbortError") {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId ? { ...m, content: m.content || "Stopped by user." } : m,
          ),
        );
      } else {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId
              ? {
                  ...m,
                  content: `Unable to reach Risk Copilot (${String(err)}). Make sure the /agent service is running on ${AGENT_BASE}.`,
                }
              : m,
          ),
        );
      }
    } finally {
      abortRef.current = null;
      setStatusText(null);
      setStreaming(false);
    }
  };

  const handleConfirmAction = async (msgId: string, action: ProposedAction, approve: boolean) => {
    if (!approve) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === msgId && m.proposed_action
            ? { ...m, proposed_action: { ...m.proposed_action, state: "cancelled" } }
            : m,
        ),
      );
      return;
    }
    try {
      const resp = await fetch(`${AGENT_BASE}/v1/agent/confirm`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Key": getApiKey(),
        },
        body: JSON.stringify({
          action_type: action.action_type,
          endpoint: action.endpoint,
          method: action.method,
          payload: action.payload,
        }),
      });
      if (!resp.ok) throw new Error(`Confirm failed (${resp.status})`);
      setMessages((prev) =>
        prev.map((m) =>
          m.id === msgId && m.proposed_action
            ? { ...m, proposed_action: { ...m.proposed_action, state: "confirmed" } }
            : m,
        ),
      );
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        { id: `err-${Date.now()}`, role: "assistant", content: `Action failed: ${String(err)}` },
      ]);
    }
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    void sendMessage(input);
  };

  const suggestions = getSuggestedQuestions(location.pathname);

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-2 text-xs dark:border-slate-800">
        <span className="inline-flex items-center gap-1.5 rounded-full bg-indigo-50 px-2.5 py-0.5 font-semibold text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300">
          <Sparkles className="h-3.5 w-3.5" /> {engineBadge}
        </span>
        <span
          className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-semibold ${
            dataMode === "live"
              ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300"
              : "bg-amber-50 text-amber-700 dark:bg-amber-950/60 dark:text-amber-300"
          }`}
        >
          {dataMode === "live" ? "Live data" : "Demo data"}
        </span>
      </div>

      <div aria-live="polite" className={`flex-1 space-y-4 overflow-y-auto p-4 ${compact ? "max-h-[60vh]" : ""}`}>
        {messages.length === 0 && (
          <div className="space-y-4">
            <div className="rounded-xl border border-indigo-100 bg-indigo-50/70 p-4 dark:border-indigo-900 dark:bg-indigo-950/40">
              <div className="flex items-center gap-2 font-bold text-indigo-900 dark:text-indigo-200">
                <Sparkles className="h-4 w-4 text-indigo-600" /> Ask me anything about lending-protocol risk
              </div>
              <p className="mt-1 text-xs text-indigo-800/80 dark:text-indigo-300">
                Every number comes directly from our risk engine tools—never guessed.
              </p>
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              {suggestions.map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => void sendMessage(q)}
                  className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-left text-xs font-medium text-slate-700 transition hover:border-indigo-400 hover:bg-indigo-50/40 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-200"
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((m) => (
          <div key={m.id} className={`flex flex-col ${m.role === "user" ? "items-end" : "items-start"}`}>
            <div
              className={`max-w-[90%] rounded-2xl px-4 py-3 text-sm ${
                m.role === "user"
                  ? "bg-indigo-600 text-white"
                  : "border border-slate-200 bg-white text-slate-800 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-100"
              }`}
            >
              {m.content ? (
                <div className="leading-relaxed">{renderFormattedText(m.content)}</div>
              ) : (
                <span className="inline-flex items-center gap-1.5 text-xs text-slate-500">
                  <span className="h-2 w-2 animate-bounce rounded-full bg-indigo-500" />{" "}
                  {statusText || "Checking live risk data..."}
                </span>
              )}

              {/* Rich Inline Components */}
              {m.rich_blocks?.map((blk, idx) => (
                <div
                  key={idx}
                  className="mt-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3 text-xs dark:border-slate-700 dark:bg-slate-800/60"
                >
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <span className="font-bold">{blk.title}</span>
                    {blk.status && <StatusBadge status={blk.status} showDot />}
                  </div>
                  {blk.metrics && (
                    <div className="grid grid-cols-2 gap-2">
                      {blk.metrics.map((mt) => (
                        <div key={mt.label} className="rounded bg-white p-2 dark:bg-slate-900">
                          <div className="text-[11px] text-slate-500">{mt.label}</div>
                          <div className="font-bold">{mt.value}</div>
                        </div>
                      ))}
                    </div>
                  )}
                  {blk.type === "cascade_chart" && blk.data && (
                    <div className="h-[180px] w-full">
                      <ResponsiveContainer width="100%" height={180}>
                        <BarChart data={blk.data}>
                          <XAxis dataKey="round" fontSize={10} />
                          <YAxis fontSize={10} />
                          <Tooltip />
                          <Bar dataKey="liquidated" fill="#4f46e5" isAnimationActive={false} />
                          <Bar dataKey="bad_debt" fill="#e11d48" isAnimationActive={false} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  )}
                  {blk.type === "chart" && blk.data && (
                    <div className="h-[180px] w-full">
                      <ResponsiveContainer width="100%" height={180}>
                        {blk.chart_type === "line" ? (
                          <LineChart data={blk.data}>
                            <XAxis dataKey="label" fontSize={10} />
                            <YAxis unit={blk.unit ?? ""} fontSize={10} />
                            <Tooltip />
                            {blk.y_label?.toLowerCase().includes("health") && (
                              <ReferenceLine y={1.0} stroke="#e11d48" strokeDasharray="3 3" />
                            )}
                            <Line type="monotone" dataKey="value" stroke="#4f46e5" strokeWidth={2} isAnimationActive={false} />
                          </LineChart>
                        ) : blk.chart_type === "area" ? (
                          <AreaChart data={blk.data}>
                            <XAxis dataKey="label" fontSize={10} />
                            <YAxis unit={blk.unit ?? ""} fontSize={10} />
                            <Tooltip />
                            <Area type="monotone" dataKey="value" stroke="#4f46e5" fill="#4f46e5" fillOpacity={0.2} isAnimationActive={false} />
                          </AreaChart>
                        ) : blk.chart_type === "donut" ? (
                          <PieChart>
                            <Pie data={blk.data} dataKey="value" nameKey="label" innerRadius={35} outerRadius={65} isAnimationActive={false}>
                              {blk.data.map((_, ci) => (
                                <Cell key={ci} fill={["#4f46e5", "#10b981", "#f59e0b", "#e11d48"][ci % 4]} />
                              ))}
                            </Pie>
                            <Tooltip />
                          </PieChart>
                        ) : (
                          <BarChart data={blk.data}>
                            <XAxis dataKey="label" fontSize={10} />
                            <YAxis unit={blk.unit ?? ""} fontSize={10} />
                            <Tooltip />
                            {blk.y_label?.toLowerCase().includes("health") && (
                              <ReferenceLine y={1.0} stroke="#e11d48" strokeDasharray="3 3" />
                            )}
                            <Bar dataKey="value" fill="#4f46e5" isAnimationActive={false} />
                          </BarChart>
                        )}
                      </ResponsiveContainer>
                    </div>
                  )}
                  {blk.type === "table" && (blk.headers || blk.columns) && blk.rows && (
                    <table className="w-full text-left text-[11px]">
                      <thead>
                        <tr className="border-b border-slate-200 dark:border-slate-700">
                          {(blk.headers ?? blk.columns ?? []).map((h) => (
                            <th key={h} className="py-1 pr-2">
                              {h}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {blk.rows.map((r, ri) => (
                          <tr key={ri}>
                            {r.map((cell, ci) => (
                              <td key={ci} className="py-1 pr-2">
                                {String(cell)}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                  {blk.link && (
                    <Link
                      to={blk.link.to}
                      className="mt-2 inline-flex items-center gap-1 font-semibold text-indigo-600 hover:underline dark:text-indigo-400"
                    >
                      {blk.link.label} <ExternalLink className="h-3 w-3" />
                    </Link>
                  )}
                </div>
              ))}

              {/* Confirmation Card for Proposed Actions */}
              {m.proposed_action && (
                <div className="mt-3 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-950 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-100">
                  <div className="font-bold">Proposed Action: {m.proposed_action.title}</div>
                  <p className="mt-1">{m.proposed_action.description}</p>
                  {m.proposed_action.state === "pending" ? (
                    <div className="mt-2.5 flex gap-2">
                      <button
                        type="button"
                        onClick={() => void handleConfirmAction(m.id, m.proposed_action!, true)}
                        className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 font-semibold text-white hover:bg-indigo-700"
                      >
                        <Check className="h-3.5 w-3.5" /> Confirm
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleConfirmAction(m.id, m.proposed_action!, false)}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-semibold text-slate-700 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
                      >
                        <X className="h-3.5 w-3.5" /> Cancel
                      </button>
                    </div>
                  ) : (
                    <div className="mt-2 font-semibold">
                      {m.proposed_action.state === "confirmed" ? "Confirmed and executed." : "Cancelled."}
                    </div>
                  )}
                </div>
              )}

              {/* Show my work collapsible */}
              {m.role === "assistant" && m.tool_traces && m.tool_traces.length > 0 && (
                <div className="mt-2 border-t border-slate-100 pt-2 dark:border-slate-800">
                  <button
                    type="button"
                    onClick={() => setOpenWorkIds((s) => ({ ...s, [m.id]: !s[m.id] }))}
                    className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                  >
                    {openWorkIds[m.id] ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                    Show my work ({m.tool_traces.length} tool call{m.tool_traces.length > 1 ? "s" : ""})
                    {m.provider && (
                      <span className="ml-1.5 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600 dark:bg-slate-800 dark:text-slate-300">
                        {m.provider === "offline" ? "Basic mode" : m.provider}
                      </span>
                    )}
                  </button>
                  {openWorkIds[m.id] && (
                    <ul className="mt-1.5 space-y-1 text-[11px] text-slate-500">
                      {m.tool_traces.map((t, ti) => (
                        <li key={ti} className="rounded bg-slate-50 p-1.5 dark:bg-slate-800/70">
                          <strong>{t.tool}</strong>
                          {isAdvanced && ` (${JSON.stringify(t.args)})`} •{" "}
                          {t.as_of ? new Date(t.as_of).toLocaleTimeString() : "live"}
                          {t.error && <span className="ml-1 font-semibold text-rose-600">Error: {t.error}</span>}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>
          </div>
        ))}
        <div ref={bottomRef} />
      </div>

      <form onSubmit={onSubmit} className="border-t border-slate-200 p-3 dark:border-slate-800">
        <div className="flex gap-2">
          <input
            ref={inputRef}
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about market safety, wallets, oracles, or crashes..."
            aria-label="Ask Risk Copilot"
            className="flex-1 rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800"
          />
          {streaming ? (
            <button
              type="button"
              onClick={() => abortRef.current?.abort()}
              className="inline-flex items-center gap-1 rounded-xl bg-rose-600 px-3 py-2 text-sm font-semibold text-white hover:bg-rose-700"
              aria-label="Stop response"
            >
              <Square className="h-4 w-4" />
            </button>
          ) : (
            <>
              {lastQuestion && (
                <button
                  type="button"
                  onClick={() => void sendMessage(lastQuestion)}
                  title="Retry last question"
                  aria-label="Retry last question"
                  className="inline-flex items-center rounded-xl border border-slate-300 px-3 py-2 text-slate-600 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
                >
                  <RotateCcw className="h-4 w-4" />
                </button>
              )}
              <button
                type="submit"
                disabled={!input.trim()}
                className="inline-flex items-center gap-1 rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
                aria-label="Send message"
              >
                <Send className="h-4 w-4" />
              </button>
            </>
          )}
        </div>
      </form>
    </div>
  );
}

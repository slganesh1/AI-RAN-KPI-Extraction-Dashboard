import React, {
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { useSearchParams } from "react-router-dom";
import {
  Bot,
  Send,
  Loader2,
  Zap,
  Network,
  BarChart3,
  AlertTriangle,
  X,
  Trash2,
  CheckCircle2,
  ChevronDown,
  Sparkles,
} from "lucide-react";
import { useAuthStore } from "../../store/auth";
import { getWorstCells, getActiveAlerts } from "../../api/client";
import clsx from "clsx";

// ── Types ─────────────────────────────────────────────────────────────────────

type EventType = "thinking" | "tool_call" | "tool_result" | "response" | "error";

interface CopilotEvent {
  type:       EventType;
  content?:   string;
  tool?:      string;
  args?:      Record<string, unknown>;
  summary?:   string;
  elapsed?:   number;
  done?:      boolean;
  message?:   string;
  iteration?: number;
}

interface ToolCallState {
  tool:     string;
  args:     Record<string, unknown>;
  status:   "pending" | "complete" | "error";
  summary?: string;
  elapsed?: number;
}

type MessageRole = "user" | "assistant";

interface ChatMessage {
  id:          string;
  role:        MessageRole;
  content:     string;
  toolCalls?:  ToolCallState[];
  isStreaming?: boolean;
  timestamp:   string;
}

// ── Constants ─────────────────────────────────────────────────────────────────

const TOOL_ICONS: Record<string, React.FC<{ className?: string }>> = {
  fetch_kpi_snapshot:  BarChart3,
  run_rca_analysis:    Zap,
  run_topology_rca:    Network,
  list_active_alerts:  AlertTriangle,
  get_network_summary: BarChart3,
  list_worst_cells:    AlertTriangle,
  get_kpi_timeseries:  BarChart3,
};

const TOOL_LABELS: Record<string, string> = {
  fetch_kpi_snapshot:  "Fetching KPI snapshot",
  run_rca_analysis:    "Running RCA analysis",
  run_topology_rca:    "Analyzing topology cascade",
  list_active_alerts:  "Retrieving active alerts",
  get_network_summary: "Fetching network summary",
  list_worst_cells:    "Finding worst cells",
  get_kpi_timeseries:  "Fetching KPI trend",
};

const LLM_OPTIONS = [
  { value: "claude",  label: "Claude (Anthropic)" },
  { value: "openai",  label: "GPT-4o (OpenAI)" },
  { value: "gemini",  label: "Gemini (Google)" },
  { value: "local",   label: "Local LLM" },
];

const STATIC_SUGGESTIONS = [
  "Is there a network cascade affecting multiple cells?",
  "How is Ericsson performing vs Nokia?",
  "What are the most critical alerts right now?",
  "Show me network summary",
];

const HISTORY_KEY  = "ran-copilot-history";
const SESSION_KEY  = "ran-copilot-session";
const LLM_KEY      = "ran-copilot-llm";
const MAX_MESSAGES = 100;

// ── Persistence helpers ───────────────────────────────────────────────────────

function loadHistory(): ChatMessage[] {
  try { return JSON.parse(localStorage.getItem(HISTORY_KEY) ?? "[]"); } catch { return []; }
}

function saveHistory(msgs: ChatMessage[]) {
  try { localStorage.setItem(HISTORY_KEY, JSON.stringify(msgs.slice(-MAX_MESSAGES))); } catch {}
}

function loadSession(): string {
  return localStorage.getItem(SESSION_KEY) ?? newUid();
}

function saveSession(id: string) {
  localStorage.setItem(SESSION_KEY, id);
}

function newUid() { return Math.random().toString(36).slice(2, 10); }

function formatTime(iso: string) {
  return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

// ── Sub-components ────────────────────────────────────────────────────────────

function ToolCallCard({ tc }: { tc: ToolCallState }) {
  const Icon  = TOOL_ICONS[tc.tool] ?? Zap;
  const label = TOOL_LABELS[tc.tool] ?? tc.tool.replace(/_/g, " ");
  return (
    <div className={clsx(
      "flex items-start gap-2.5 px-3 py-2 rounded-lg border text-xs my-1",
      tc.status === "complete"
        ? "bg-ran-card/60 border-ran-border/40 text-ran-muted"
        : tc.status === "error"
        ? "bg-ran-danger/10 border-ran-danger/30 text-ran-danger"
        : "bg-ran-accent/5 border-ran-accent/20 text-ran-accent animate-pulse"
    )}>
      {tc.status === "pending" ? (
        <Loader2 className="w-3.5 h-3.5 mt-0.5 flex-shrink-0 animate-spin" />
      ) : tc.status === "complete" ? (
        <CheckCircle2 className="w-3.5 h-3.5 mt-0.5 flex-shrink-0 text-ran-success" />
      ) : (
        <X className="w-3.5 h-3.5 mt-0.5 flex-shrink-0" />
      )}
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2">
          <Icon className="w-3 h-3 flex-shrink-0" />
          <span className="font-medium">{label}</span>
          {tc.status === "complete" && tc.elapsed !== undefined && (
            <span className="text-ran-muted ml-auto">{tc.elapsed}s</span>
          )}
        </div>
        {tc.summary && tc.status === "complete" && (
          <p className="mt-0.5 text-ran-muted truncate">{tc.summary}</p>
        )}
        {tc.args && tc.status !== "complete" && (
          <p className="mt-0.5 text-ran-muted truncate">
            {Object.entries(tc.args).filter(([, v]) => v != null).map(([k, v]) => `${k}=${v}`).join(", ")}
          </p>
        )}
      </div>
    </div>
  );
}

function MessageBubble({ msg }: { msg: ChatMessage }) {
  const isUser = msg.role === "user";
  return (
    <div className={clsx("flex gap-3", isUser && "flex-row-reverse")}>
      <div className={clsx(
        "w-7 h-7 rounded-full flex-shrink-0 flex items-center justify-center text-xs font-bold mt-0.5",
        isUser
          ? "bg-ran-accent/20 border border-ran-accent/30 text-ran-accent"
          : "bg-indigo-500/20 border border-indigo-500/30 text-indigo-400"
      )}>
        {isUser ? "U" : <Bot className="w-3.5 h-3.5" />}
      </div>

      <div className={clsx("flex-1 min-w-0 max-w-[80%]", isUser && "items-end flex flex-col")}>
        {!isUser && msg.toolCalls && msg.toolCalls.length > 0 && (
          <div className="mb-1.5 space-y-0.5">
            {msg.toolCalls.map((tc, i) => <ToolCallCard key={i} tc={tc} />)}
          </div>
        )}
        {msg.content && (
          <div className={clsx(
            "rounded-xl px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap break-words",
            isUser
              ? "bg-ran-accent/15 border border-ran-accent/20 text-ran-text"
              : "bg-ran-card border border-ran-border text-ran-text"
          )}>
            {msg.content}
            {msg.isStreaming && (
              <span className="inline-block w-1.5 h-4 bg-ran-accent ml-0.5 animate-pulse rounded-sm align-middle" />
            )}
          </div>
        )}
        <span className="text-[10px] text-ran-muted mt-1 px-1">{formatTime(msg.timestamp)}</span>
      </div>
    </div>
  );
}

function ThinkingDots() {
  return (
    <div className="flex gap-3">
      <div className="w-7 h-7 rounded-full flex-shrink-0 bg-indigo-500/20 border border-indigo-500/30 flex items-center justify-center">
        <Bot className="w-3.5 h-3.5 text-indigo-400" />
      </div>
      <div className="bg-ran-card border border-ran-border rounded-xl px-4 py-3 flex gap-1.5 items-center">
        {[0, 1, 2].map((i) => (
          <span key={i} className="w-1.5 h-1.5 rounded-full bg-ran-accent animate-bounce"
            style={{ animationDelay: `${i * 150}ms` }} />
        ))}
      </div>
    </div>
  );
}

function LLMSelector({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const selected = LLM_OPTIONS.find((o) => o.value === value) ?? LLM_OPTIONS[0];

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, []);

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setOpen((p) => !p)}
        className="flex items-center gap-1.5 text-xs text-ran-muted hover:text-ran-text border border-ran-border hover:border-ran-accent/40 bg-ran-card px-2.5 py-1.5 rounded-lg transition-all"
      >
        <Sparkles className="w-3 h-3 text-indigo-400" />
        <span>{selected.label}</span>
        <ChevronDown className={clsx("w-3 h-3 transition-transform", open && "rotate-180")} />
      </button>
      {open && (
        <div className="absolute right-0 top-full mt-1 z-50 bg-ran-surface border border-ran-border rounded-xl shadow-xl py-1 min-w-[160px]">
          {LLM_OPTIONS.map((opt) => (
            <button
              key={opt.value}
              onClick={() => { onChange(opt.value); setOpen(false); }}
              className={clsx(
                "w-full text-left px-3 py-2 text-xs transition-colors",
                opt.value === value
                  ? "text-ran-accent bg-ran-accent/5"
                  : "text-ran-muted hover:text-ran-text hover:bg-ran-card"
              )}
            >
              {opt.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

// ── Main Component ────────────────────────────────────────────────────────────

export default function CopilotTab() {
  const [searchParams] = useSearchParams();
  const { token }      = useAuthStore();

  // Persistent state
  const [messages,  setMessages]  = useState<ChatMessage[]>(loadHistory);
  const [sessionId, setSessionId] = useState<string>(loadSession);
  const [llm,       setLlm]       = useState<string>(
    () => localStorage.getItem(LLM_KEY) ?? "claude"
  );

  // Transient state
  const [input,     setInput]     = useState("");
  const [streaming, setStreaming] = useState(false);
  const [showSuggs, setShowSuggs] = useState(() => loadHistory().length === 0);
  const [dynSuggs,  setDynSuggs]  = useState<string[]>(STATIC_SUGGESTIONS);

  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef  = useRef<HTMLTextAreaElement>(null);
  const abortRef  = useRef<AbortController | null>(null);

  const ctxCellId  = searchParams.get("cell_id");
  const ctxVendor  = searchParams.get("vendor");
  const kpiContext = ctxCellId ? { cell_id: ctxCellId, vendor: ctxVendor } : undefined;

  // Persist session id
  useEffect(() => { saveSession(sessionId); }, [sessionId]);

  // Persist LLM choice
  useEffect(() => { localStorage.setItem(LLM_KEY, llm); }, [llm]);

  // Persist messages whenever they change
  useEffect(() => {
    const finished = messages.filter((m) => !m.isStreaming);
    saveHistory(finished);
  }, [messages]);

  // Scroll to bottom on new messages
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  // Pre-fill input if navigated from another tab with cell context
  useEffect(() => {
    const alertPrefill = sessionStorage.getItem("copilot_prefill");
    if (alertPrefill) {
      sessionStorage.removeItem("copilot_prefill");
      setInput(alertPrefill);
      setTimeout(() => inputRef.current?.focus(), 100);
    } else if (ctxCellId && messages.length === 0) {
      setInput(`Why is ${ctxCellId} degrading?`);
    }
  }, [ctxCellId]); // eslint-disable-line

  // Build dynamic suggestions from live data
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [worstResp, alertResp] = await Promise.allSettled([
          getWorstCells({ kpi_name: "sinr_db", limit: 1 }),
          getActiveAlerts({ severity: "critical", page_size: 1 }),
        ]);

        const suggs: string[] = [];

        if (worstResp.status === "fulfilled") {
          const cells = (worstResp.value as any)?.cells ?? [];
          if (cells.length > 0) {
            suggs.push(`Why is ${cells[0].cell_id} degrading?`);
            suggs.push(`Run RCA on ${cells[0].cell_id}`);
          }
        }

        if (alertResp.status === "fulfilled") {
          const total = (alertResp.value as any)?.total ?? 0;
          if (total > 0) suggs.push(`Summarize today's ${total} critical alerts`);
        }

        suggs.push("Compare Ericsson vs Nokia SINR today");
        suggs.push("Show worst performing cells");

        if (!cancelled) setDynSuggs(suggs.slice(0, 6));
      } catch {
        // keep static suggestions
      }
    })();
    return () => { cancelled = true; };
  }, []);

  // ── Send message ─────────────────────────────────────────────────────────────

  const sendMessage = useCallback(
    async (text: string) => {
      if (!text.trim() || streaming) return;

      setShowSuggs(false);
      setStreaming(true);

      const userMsg: ChatMessage = {
        id:        newUid(),
        role:      "user",
        content:   text.trim(),
        timestamp: new Date().toISOString(),
      };

      const assistantId  = newUid();
      const assistantMsg: ChatMessage = {
        id:          assistantId,
        role:        "assistant",
        content:     "",
        toolCalls:   [],
        isStreaming: true,
        timestamp:   new Date().toISOString(),
      };

      setMessages((prev) => [...prev, userMsg, assistantMsg]);
      setInput("");

      abortRef.current = new AbortController();

      try {
        const res = await fetch("/api/v1/copilot/stream", {
          method:  "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization:  `Bearer ${token}`,
          },
          body:   JSON.stringify({
            message:      text.trim(),
            session_id:   sessionId,
            kpi_context:  kpiContext,
            llm_provider: llm,
          }),
          signal: abortRef.current.signal,
        });

        if (!res.ok) throw new Error(`HTTP ${res.status}`);

        const reader  = res.body!.getReader();
        const decoder = new TextDecoder();
        let buf = "";

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;

          buf += decoder.decode(value, { stream: true });
          const lines = buf.split("\n");
          buf = lines.pop() ?? "";

          for (const line of lines) {
            if (!line.startsWith("data: ")) continue;
            const raw = line.slice(6).trim();
            if (raw === "[DONE]") break;

            let event: CopilotEvent;
            try { event = JSON.parse(raw); } catch { continue; }

            setMessages((prev) =>
              prev.map((m) => {
                if (m.id !== assistantId) return m;

                if (event.type === "tool_call") {
                  return {
                    ...m,
                    toolCalls: [...(m.toolCalls ?? []), { tool: event.tool!, args: event.args ?? {}, status: "pending" }],
                  };
                }
                if (event.type === "tool_result") {
                  return {
                    ...m,
                    toolCalls: (m.toolCalls ?? []).map((tc) =>
                      tc.tool === event.tool && tc.status === "pending"
                        ? { ...tc, status: "complete" as const, summary: event.summary, elapsed: event.elapsed }
                        : tc
                    ),
                  };
                }
                if (event.type === "response" && event.content) {
                  return { ...m, content: m.content + event.content };
                }
                if (event.type === "response" && event.done) {
                  return { ...m, isStreaming: false };
                }
                if (event.type === "error") {
                  return { ...m, content: m.content || `Error: ${event.message}`, isStreaming: false };
                }
                return m;
              })
            );
          }
        }
      } catch (err: unknown) {
        if ((err as Error)?.name === "AbortError") return;
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId
              ? { ...m, content: `Connection error: ${(err as Error).message}`, isStreaming: false }
              : m
          )
        );
      } finally {
        setStreaming(false);
        setMessages((prev) =>
          prev.map((m) => m.id === assistantId ? { ...m, isStreaming: false } : m)
        );
      }
    },
    [streaming, token, sessionId, kpiContext, llm]
  );

  const handleSubmit = (e: React.FormEvent) => { e.preventDefault(); sendMessage(input); };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendMessage(input); }
  };

  const handleClear = async () => {
    if (streaming) abortRef.current?.abort();
    const newSession = newUid();
    setMessages([]);
    setShowSuggs(true);
    setSessionId(newSession);
    saveSession(newSession);
    localStorage.removeItem(HISTORY_KEY);
    try {
      await fetch("/api/v1/copilot/clear", {
        method:  "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body:    JSON.stringify({ session_id: sessionId }),
      });
    } catch {}
  };

  // ── Render ────────────────────────────────────────────────────────────────────

  const isEmpty = messages.length === 0;

  return (
    <div className="flex flex-col h-full bg-ran-bg">
      {/* Header */}
      <div className="flex items-center justify-between px-6 py-4 border-b border-ran-border bg-ran-surface flex-shrink-0">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-indigo-500/15 border border-indigo-500/25 flex items-center justify-center">
            <Bot className="w-5 h-5 text-indigo-400" />
          </div>
          <div>
            <h1 className="text-ran-text font-semibold text-base">AI Copilot</h1>
            <p className="text-ran-muted text-xs">
              Ask anything about your RAN — fetches live data, runs RCA, explains in plain English
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {ctxCellId && (
            <span className="text-xs bg-ran-accent/10 border border-ran-accent/20 text-ran-accent px-2.5 py-1 rounded-full">
              Context: {ctxCellId}
            </span>
          )}

          {/* LLM selector */}
          <LLMSelector value={llm} onChange={setLlm} />

          <button
            onClick={handleClear}
            className="flex items-center gap-1.5 text-xs text-ran-muted hover:text-ran-danger transition-colors px-2.5 py-1.5 rounded-lg hover:bg-ran-card"
          >
            <Trash2 className="w-3.5 h-3.5" />
            Clear
          </button>
        </div>
      </div>

      {/* Persistent history notice */}
      {!isEmpty && (
        <div className="flex items-center justify-between px-6 py-1.5 border-b border-ran-border/50 bg-ran-surface/50 flex-shrink-0">
          <span className="text-[10px] text-ran-muted">
            {messages.filter((m) => !m.isStreaming).length} messages · saved across reloads
          </span>
          <button
            onClick={handleClear}
            className="text-[10px] text-ran-muted hover:text-ran-danger transition-colors"
          >
            Clear history
          </button>
        </div>
      )}

      {/* Messages */}
      <div className="flex-1 overflow-y-auto px-6 py-6 space-y-5">
        {/* Welcome / empty state */}
        {isEmpty && (
          <div className="flex flex-col items-center justify-center h-full text-center gap-6 py-8">
            <div className="w-16 h-16 rounded-2xl bg-indigo-500/10 border border-indigo-500/20 flex items-center justify-center">
              <Bot className="w-8 h-8 text-indigo-400" />
            </div>
            <div>
              <h2 className="text-ran-text text-lg font-semibold mb-1">RAN AI Copilot</h2>
              <p className="text-ran-muted text-sm max-w-md">
                Ask about cell degradation, network anomalies, or KPI trends.
                I'll fetch live data, run analysis, and explain what's happening.
              </p>
            </div>

            {showSuggs && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-w-xl w-full">
                {dynSuggs.map((s) => (
                  <button
                    key={s}
                    onClick={() => sendMessage(s)}
                    className="text-left text-xs px-3.5 py-2.5 rounded-xl bg-ran-card border border-ran-border text-ran-muted hover:text-ran-text hover:border-ran-accent/30 hover:bg-ran-accent/5 transition-all"
                  >
                    {s}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {messages.map((msg) => (
          <MessageBubble key={msg.id} msg={msg} />
        ))}

        {streaming && messages[messages.length - 1]?.role === "user" && (
          <ThinkingDots />
        )}

        <div ref={bottomRef} />
      </div>

      {/* Quick suggestion pills after first message */}
      {!isEmpty && !streaming && (
        <div className="px-6 pb-2 flex gap-2 overflow-x-auto flex-shrink-0">
          {dynSuggs.slice(0, 4).map((s) => (
            <button
              key={s}
              onClick={() => sendMessage(s)}
              className="flex-shrink-0 text-xs px-3 py-1.5 rounded-full bg-ran-card border border-ran-border text-ran-muted hover:text-ran-accent hover:border-ran-accent/30 transition-all"
            >
              {s}
            </button>
          ))}
        </div>
      )}

      {/* Input */}
      <div className="flex-shrink-0 px-6 py-4 border-t border-ran-border bg-ran-surface">
        <form onSubmit={handleSubmit} className="flex gap-3 items-end">
          <div className="flex-1 relative">
            <textarea
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Ask about a cell, alert, or network condition…"
              rows={1}
              disabled={streaming}
              className={clsx(
                "w-full bg-ran-card border border-ran-border rounded-xl px-4 py-3",
                "text-sm text-ran-text placeholder-ran-muted resize-none",
                "focus:outline-none focus:border-ran-accent/50 focus:ring-1 focus:ring-ran-accent/20",
                "disabled:opacity-50 transition-colors max-h-32 overflow-y-auto"
              )}
              style={{ minHeight: "44px" }}
              onInput={(e) => {
                const el = e.currentTarget;
                el.style.height = "auto";
                el.style.height = Math.min(el.scrollHeight, 128) + "px";
              }}
            />
          </div>

          <button
            type="submit"
            disabled={!input.trim() || streaming}
            className={clsx(
              "w-10 h-10 rounded-xl flex items-center justify-center flex-shrink-0 transition-all",
              input.trim() && !streaming
                ? "bg-ran-accent text-ran-bg hover:bg-ran-accent/90"
                : "bg-ran-card border border-ran-border text-ran-muted cursor-not-allowed"
            )}
          >
            {streaming ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
          </button>
        </form>
        <p className="text-[10px] text-ran-muted mt-2 text-center">
          Press Enter to send · Shift+Enter for new line · Using {LLM_OPTIONS.find((o) => o.value === llm)?.label}
        </p>
      </div>
    </div>
  );
}

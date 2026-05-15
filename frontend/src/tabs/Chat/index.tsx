import React, { useState, useRef, useEffect, useCallback } from "react";
import { MessageSquare, Send, Trash2, Loader2, Bot, User, Sparkles, Activity, TrendingUp, Search, MessageCircle } from "lucide-react";
import ReactMarkdown from "react-markdown";
import { sendChatMessage, clearChatSession } from "../../api/client";
import type { ChatMessage, ChatIntent } from "../../types";
import clsx from "clsx";

const INTENT_LABELS: Record<ChatIntent, { label: string; color: string; Icon: React.ElementType }> = {
  rca:          { label: "RCA",        color: "text-ran-danger  bg-ran-danger/10  border-ran-danger/30",  Icon: Activity      },
  prediction:   { label: "Forecast",   color: "text-yellow-400  bg-yellow-400/10  border-yellow-400/30",  Icon: TrendingUp    },
  kpi_query:    { label: "KPI Query",  color: "text-ran-accent  bg-ran-accent/10  border-ran-accent/30",  Icon: Search        },
  general_chat: { label: "Chat",       color: "text-ran-muted   bg-ran-surface    border-ran-border",     Icon: MessageCircle },
};

const SESSION_ID = `ran-chat-${Date.now()}`;

const SUGGESTED_QUESTIONS = [
  "Why is cell ERICSSON_CELL_001 dropping calls?",
  "Which cells have SINR below 5 dB?",
  "Compare throughput between Ericsson and Nokia",
  "What does high PRB utilization mean?",
  "Show me capacity risk cells",
  "Explain the CONGESTION correlation rule",
  "How do I improve VoLTE MOS scores?",
];

export default function Chat() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [llm, setLlm] = useState<"claude" | "openai">("claude");
  const [error, setError] = useState("");
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  const sendMessage = useCallback(async (text: string) => {
    if (!text.trim() || loading) return;

    const userMsg: ChatMessage = {
      role: "user",
      content: text.trim(),
      timestamp: new Date().toISOString(),
    };

    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setLoading(true);
    setError("");

    try {
      const response = await sendChatMessage(text.trim(), SESSION_ID, undefined, llm);
      const aiMsg: ChatMessage = {
        role: "assistant",
        content: response.response,
        timestamp: response.timestamp,
        model: response.model,
        suggestions: response.suggestions,
        intent: response.intent,
      };
      setMessages((prev) => [...prev, aiMsg]);
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to get response. Check your API keys.");
    } finally {
      setLoading(false);
    }
  }, [loading, llm]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage(input);
    }
  };

  const clearChat = async () => {
    await clearChatSession(SESSION_ID);
    setMessages([]);
    setError("");
  };

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="flex items-center justify-between px-6 py-4 border-b border-ran-border flex-shrink-0">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-2">
            <MessageSquare className="w-5 h-5 text-ran-accent" />
            AI Chat Interface
          </h1>
          <p className="text-ran-muted text-sm mt-0.5">Ask anything about RAN KPIs and network performance</p>
        </div>
        <div className="flex items-center gap-3">
          {/* LLM selector */}
          <div className="flex rounded-lg border border-ran-border overflow-hidden">
            {(["claude", "openai"] as const).map((l) => (
              <button
                key={l}
                onClick={() => setLlm(l)}
                className={clsx(
                  "px-4 py-2 text-xs font-medium transition-colors",
                  llm === l ? "bg-ran-accent text-white" : "bg-ran-surface text-ran-muted hover:text-ran-text"
                )}
              >
                {l === "claude" ? "Claude" : "GPT-4o"}
              </button>
            ))}
          </div>
          {messages.length > 0 && (
            <button
              onClick={clearChat}
              className="p-2 rounded-lg bg-ran-card border border-ran-border text-ran-muted hover:text-ran-danger transition-colors"
              title="Clear chat"
            >
              <Trash2 className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto px-6 py-4 space-y-4">

        {/* Welcome state */}
        {messages.length === 0 && (
          <div className="flex flex-col items-center justify-center h-full space-y-6 pb-8">
            <div className="w-16 h-16 rounded-2xl bg-ran-accent/15 border border-ran-accent/30 flex items-center justify-center">
              <Sparkles className="w-8 h-8 text-ran-accent" />
            </div>
            <div className="text-center">
              <h2 className="text-lg font-semibold text-ran-text">RAN AI Assistant</h2>
              <p className="text-ran-muted text-sm mt-1">
                Powered by {llm === "claude" ? "Claude claude-sonnet-4-6" : "GPT-4o"}
              </p>
            </div>
            {/* Suggestions */}
            <div className="w-full max-w-xl">
              <p className="text-xs text-ran-muted text-center mb-3">Try asking:</p>
              <div className="grid grid-cols-1 gap-2">
                {SUGGESTED_QUESTIONS.map((q) => (
                  <button
                    key={q}
                    onClick={() => sendMessage(q)}
                    className="text-left text-xs text-ran-text px-4 py-2.5 rounded-xl
                               bg-ran-card border border-ran-border hover:border-ran-accent/50
                               hover:bg-ran-accent/5 transition-all"
                  >
                    {q}
                  </button>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* Message list */}
        {messages.map((msg, i) => (
          <div key={i} className={clsx("flex gap-3", msg.role === "user" ? "justify-end" : "justify-start")}>
            {msg.role === "assistant" && (
              <div className="w-7 h-7 rounded-full bg-ran-accent/20 border border-ran-accent/30 flex items-center justify-center flex-shrink-0 mt-1">
                <Bot className="w-3.5 h-3.5 text-ran-accent" />
              </div>
            )}

            <div className={clsx(
              "max-w-[75%] space-y-2",
              msg.role === "user" ? "items-end" : "items-start"
            )}>
              <div className={clsx(
                "rounded-2xl px-4 py-3 text-sm leading-relaxed",
                msg.role === "user"
                  ? "bg-ran-accent text-white rounded-br-sm"
                  : "bg-ran-card border border-ran-border text-ran-text rounded-bl-sm"
              )}>
                {msg.role === "assistant" ? (
                  <div className="prose prose-invert prose-sm max-w-none
                                  prose-p:my-1 prose-headings:text-ran-text prose-code:text-ran-accent
                                  prose-pre:bg-ran-surface prose-pre:border prose-pre:border-ran-border
                                  prose-li:my-0.5 prose-strong:text-ran-text">
                    <ReactMarkdown>{msg.content}</ReactMarkdown>
                  </div>
                ) : (
                  <p>{msg.content}</p>
                )}
              </div>

              {/* Metadata */}
              <div className={clsx(
                "flex items-center gap-2 text-[10px] text-ran-muted px-1",
                msg.role === "user" ? "justify-end" : "justify-start"
              )}>
                {msg.intent && msg.role === "assistant" && (() => {
                  const meta = INTENT_LABELS[msg.intent!] ?? INTENT_LABELS.general_chat;
                  const Icon = meta.Icon;
                  return (
                    <span className={clsx("flex items-center gap-1 px-1.5 py-0.5 rounded border text-[10px] font-medium", meta.color)}>
                      <Icon className="w-2.5 h-2.5" />
                      {meta.label}
                    </span>
                  );
                })()}
                {msg.model && <span className="text-ran-accent">{msg.model}</span>}
                <span>{new Date(msg.timestamp).toLocaleTimeString()}</span>
              </div>

              {/* Follow-up suggestions */}
              {msg.role === "assistant" && msg.suggestions?.length ? (
                <div className="flex flex-wrap gap-1.5 mt-1">
                  {msg.suggestions.map((s) => (
                    <button
                      key={s}
                      onClick={() => sendMessage(s)}
                      className="text-[11px] px-2.5 py-1 rounded-lg border border-ran-border
                                 bg-ran-surface text-ran-muted hover:text-ran-accent hover:border-ran-accent/40
                                 transition-colors"
                    >
                      {s}
                    </button>
                  ))}
                </div>
              ) : null}
            </div>

            {msg.role === "user" && (
              <div className="w-7 h-7 rounded-full bg-ran-surface border border-ran-border flex items-center justify-center flex-shrink-0 mt-1">
                <User className="w-3.5 h-3.5 text-ran-muted" />
              </div>
            )}
          </div>
        ))}

        {/* Typing indicator */}
        {loading && (
          <div className="flex gap-3 justify-start">
            <div className="w-7 h-7 rounded-full bg-ran-accent/20 border border-ran-accent/30 flex items-center justify-center flex-shrink-0">
              <Bot className="w-3.5 h-3.5 text-ran-accent" />
            </div>
            <div className="bg-ran-card border border-ran-border rounded-2xl rounded-bl-sm px-4 py-3">
              <div className="flex gap-1.5 items-center">
                <div className="w-1.5 h-1.5 rounded-full bg-ran-accent animate-bounce" style={{ animationDelay: "0ms" }} />
                <div className="w-1.5 h-1.5 rounded-full bg-ran-accent animate-bounce" style={{ animationDelay: "150ms" }} />
                <div className="w-1.5 h-1.5 rounded-full bg-ran-accent animate-bounce" style={{ animationDelay: "300ms" }} />
              </div>
            </div>
          </div>
        )}

        {/* Error */}
        {error && (
          <div className="flex items-center gap-2 text-ran-danger text-xs bg-ran-danger/10 border border-ran-danger/20 rounded-xl px-4 py-3 max-w-lg">
            {error}
          </div>
        )}

        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <div className="px-6 pb-6 pt-3 border-t border-ran-border flex-shrink-0">
        <div className="flex gap-3 items-end">
          <div className="flex-1 relative">
            <textarea
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Ask about KPIs, alerts, RCA, or network optimization…"
              rows={2}
              className="w-full bg-ran-card border border-ran-border rounded-xl px-4 py-3 pr-12
                         text-sm text-ran-text placeholder-ran-muted resize-none
                         focus:outline-none focus:border-ran-accent transition-colors"
            />
          </div>
          <button
            onClick={() => sendMessage(input)}
            disabled={!input.trim() || loading}
            className="p-3 rounded-xl bg-ran-accent hover:bg-sky-400 disabled:opacity-40
                       text-white transition-colors flex-shrink-0"
          >
            {loading ? <Loader2 className="w-5 h-5 animate-spin" /> : <Send className="w-5 h-5" />}
          </button>
        </div>
        <p className="text-[10px] text-ran-muted mt-2 text-center">
          Enter to send · Shift+Enter for new line · Responses powered by {llm === "claude" ? "Anthropic Claude" : "OpenAI GPT-4o"}
        </p>
      </div>
    </div>
  );
}

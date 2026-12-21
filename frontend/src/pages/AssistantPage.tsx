import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  ArrowUpRight,
  AudioLines,
  Bot,
  Calendar,
  CheckCircle2,
  Clock,
  Cpu,
  RotateCcw,
  Send,
  ShieldAlert,
  Stethoscope,
  User,
  Wrench,
  XCircle,
} from "lucide-react";
import { motion } from "framer-motion";
import { AgentTopologyPanel, EDITORIAL_EASE, ToolkitRow } from "../components/MotionPrimitives";
import { useAuth } from "../hooks/useAuth";
import { hospitalApi } from "../services/api";
import type { AgentStep, ChatTurnResult, ToolCallTrace } from "../types/hospital";

interface ChatBubble {
  id: string;
  sender: "user" | "assistant";
  content: string;
  route?: string;
  llm_provider?: string;
  execution_trace?: AgentStep[];
  tool_calls?: ToolCallTrace[];
  requires_confirmation?: boolean;
  pending_confirmation?: Record<string, unknown> | null;
  structured_data?: ChatTurnResult["structured_data"];
}

const SUGGESTED_QUESTIONS = [
  "Find all cardiologists.",
  "Which doctors are available tomorrow?",
  "Which doctor has the earliest available slot?",
  "What are the hospital visiting hours?",
  "What documents are required for a visit?",
  "Show my upcoming appointments.",
];

const DOCTOR_SUGGESTED_QUESTIONS = [
  "Schedule my appointments tomorrow.",
  "Schedule my appointments on 2026-12-20.",
  "Schedule my slots on December 25 at 10:00 AM.",
  "Show my schedule.",
  "Show my booked appointments.",
];

function getOrCreateSessionId(): string {
  const existing = localStorage.getItem("medflow_chat_session");
  if (existing) return existing;
  const created = `web_${crypto.randomUUID().slice(0, 12)}`;
  localStorage.setItem("medflow_chat_session", created);
  return created;
}

export function AssistantPage() {
  const { session, openAuthModal } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const [sessionId, setSessionId] = useState<string>(getOrCreateSessionId);
  const [messages, setMessages] = useState<ChatBubble[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [liveSteps, setLiveSteps] = useState<AgentStep[]>([]);
  const [liveTools, setLiveTools] = useState<ToolCallTrace[]>([]);
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    hospitalApi
      .getChatHistory(sessionId)
      .then((res) => {
        if (!active || !res.messages.length) return;
        setMessages(
          res.messages.map((m) => ({
            id: m.id,
            sender: m.sender,
            content: m.content,
            route: m.route,
            llm_provider: m.llm_provider,
            execution_trace: m.execution_trace,
            tool_calls: m.tool_calls,
            requires_confirmation: m.requires_confirmation,
            pending_confirmation: m.pending_confirmation,
          }))
        );
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [sessionId]);

  useEffect(() => {
    const q = searchParams.get("q");
    if (q) {
      setSearchParams({}, { replace: true });
      void sendMessage(q);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, liveSteps]);

  const sendMessage = async (textToSend: string) => {
    const trimmed = textToSend.trim();
    if (!trimmed || streaming) return;

    setError(null);
    setInput("");
    setStreaming(true);
    setLiveSteps([]);
    setLiveTools([]);

    const userMsg: ChatBubble = {
      id: `u_${Date.now()}`,
      sender: "user",
      content: trimmed,
    };
    const assistantId = `a_${Date.now()}`;
    const placeholderMsg: ChatBubble = {
      id: assistantId,
      sender: "assistant",
      content: "",
    };

    setMessages((prev) => [...prev, userMsg, placeholderMsg]);

    try {
      await hospitalApi.streamChat(trimmed, sessionId, {
        onSession: (sid) => {
          setSessionId(sid);
          localStorage.setItem("medflow_chat_session", sid);
        },
        onAgentStep: (step) => {
          setLiveSteps((prev) => [...prev, step]);
        },
        onToolCall: (tc) => {
          setLiveTools((prev) => [...prev, tc]);
        },
        onToken: (chunk) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId ? { ...m, content: m.content + chunk } : m
            )
          );
        },
        onDone: (final) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId
                ? {
                    ...m,
                    content: final.response,
                    route: final.route,
                    llm_provider: final.llm_provider,
                    execution_trace: final.execution_trace,
                    tool_calls: final.tool_calls,
                    requires_confirmation: final.requires_confirmation,
                    pending_confirmation: final.pending_confirmation,
                    structured_data: final.structured_data,
                  }
                : m
            )
          );
        },
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reach AI assistant");
      setMessages((prev) => prev.filter((m) => m.id !== assistantId || m.content.length > 0));
    } finally {
      setStreaming(false);
    }
  };

  const handleReset = async () => {
    await hospitalApi.clearChatHistory(sessionId).catch(() => {});
    const fresh = `web_${crypto.randomUUID().slice(0, 12)}`;
    localStorage.setItem("medflow_chat_session", fresh);
    setSessionId(fresh);
    setMessages([]);
    setLiveSteps([]);
    setLiveTools([]);
    setError(null);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-4 border-b border-[var(--border-subtle)] pb-5 sm:flex-row sm:items-end">
        <div>
          <div className="font-mono-id text-[11px] uppercase tracking-[0.2em] text-[var(--volt-text)]">
            / 01 — LANGGRAPH MULTI-AGENT COORDINATOR
          </div>
          <h1 className="font-display mt-2 text-3xl font-bold uppercase tracking-tight sm:text-4xl">
            AI Clinical Assistant
          </h1>
        </div>
        <div className="font-mono-id text-xs text-[var(--text-muted)]">
          SESSION {sessionId} •{" "}
          {session
            ? session.role === "staff"
              ? session.staff_id
                ? `STAFF ${session.staff_name ?? ""} (${session.staff_id})`.trim()
                : "STAFF AUTHORIZED"
              : session.role === "doctor"
              ? `${session.doctor_name ?? "DOCTOR"} (${session.doctor_id})`
              : `VERIFIED ${session.patient_id}`
            : "PUBLIC MODE"}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Main Chat Canvas */}
        <div className="surface-card flex h-[calc(100vh-14.5rem)] min-h-[540px] flex-col overflow-hidden lg:col-span-8">
          {/* Chat Header */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] px-5 py-3.5">
            <div className="flex items-center gap-3">
              <div className="flex h-9 w-9 items-center justify-center bg-[var(--volt)] text-[var(--volt-ink)]">
                <Bot className="h-5 w-5" />
              </div>
              <div>
                <div className="font-display text-sm font-bold uppercase tracking-tight">
                  MedFlow AI Coordinator
                </div>
                <div className="font-mono-id text-[11px] text-[var(--text-muted)]">
                  SSE Streaming • Live SQLite Grounding
                </div>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <Link
                to="/voice"
                className="volt-btn inline-flex items-center gap-1.5 px-3 py-1.5 font-mono-id text-[11px] font-bold uppercase tracking-wider"
              >
                <AudioLines className="h-3.5 w-3.5" />
                Voice Mode
              </Link>
              {!session && (
                <button
                  type="button"
                  onClick={openAuthModal}
                  className="border border-[var(--border-subtle)] px-2.5 py-1.5 font-mono-id text-[11px] uppercase tracking-wider text-[var(--volt-text)] hover:border-[var(--border-strong)]"
                >
                  Verify Identity
                </button>
              )}
              <button
                type="button"
                onClick={handleReset}
                className="inline-flex items-center gap-1.5 border border-[var(--border-subtle)] px-2.5 py-1.5 font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)] hover:border-[var(--border-strong)]"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                New Chat
              </button>
            </div>
          </div>

          {/* Message Stream */}
          <div data-lenis-prevent className="flex-1 space-y-4 overflow-y-auto p-5">
            {messages.length === 0 && (
              <div className="mx-auto max-w-2xl py-4">
                <div className="font-mono-id text-[11px] uppercase tracking-[0.18em] text-[var(--volt-text)]">
                  / SUGGESTED QUERIES
                </div>
                <h2 className="font-display mt-2 text-2xl font-bold uppercase tracking-tight">
                  Ask anything about doctors, slots, or bookings
                </h2>
                <p className="mt-1 text-xs text-[var(--text-muted)]">
                  Every answer is verified against live SQLite tables and approved hospital policies.
                </p>
                <div className="mt-5 border-t border-[var(--border-subtle)]">
                  {(session?.role === "doctor" ? DOCTOR_SUGGESTED_QUESTIONS : SUGGESTED_QUESTIONS).map((q, idx) => (
                    <ToolkitRow
                      key={q}
                      index={String(idx + 1).padStart(2, "0")}
                      title={q}
                      badge="ASK ↗"
                      onClick={() => void sendMessage(q)}
                    />
                  ))}
                </div>
              </div>
            )}

            {messages.map((msg) => (
              <motion.div
                key={msg.id}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.25, ease: EDITORIAL_EASE }}
                className={`flex gap-3 ${msg.sender === "user" ? "justify-end" : "justify-start"}`}
              >
                {msg.sender === "assistant" && (
                  <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center bg-[var(--volt)] text-[var(--volt-ink)]">
                    <Bot className="h-4 w-4" />
                  </div>
                )}

                <div
                  className={`max-w-[85%] space-y-2.5 px-4 py-3 text-sm ${
                    msg.sender === "user"
                      ? "bg-[var(--volt)] font-medium text-[var(--volt-ink)]"
                      : "border border-[var(--border-subtle)] bg-[var(--bg-elevated)] text-[var(--text-primary)]"
                  }`}
                >
                  {msg.sender === "assistant" && msg.route && (
                    <div className="flex flex-wrap items-center gap-1.5 font-mono-id text-[10px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
                      <span className="border border-[var(--volt-text)]/40 bg-[var(--accent-soft)] px-1.5 py-0.5 text-[var(--volt-text)]">
                        {msg.route} agent
                      </span>
                      {msg.llm_provider && (
                        <span className="border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-1.5 py-0.5">
                          {msg.llm_provider}
                        </span>
                      )}
                    </div>
                  )}

                  <div className="whitespace-pre-wrap leading-relaxed">
                    {msg.content || (streaming ? "Thinking..." : "")}
                  </div>

                  {/* Structured Doctor Cards */}
                  {msg.structured_data?.doctors && msg.structured_data.doctors.length > 0 && (
                    <div className="grid grid-cols-1 gap-2 pt-1 sm:grid-cols-2">
                      {msg.structured_data.doctors.map((doc) => (
                        <div
                          key={doc.doctor_id}
                          className="border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 text-xs"
                        >
                          <div className="flex items-center justify-between font-semibold">
                            <span className="flex items-center gap-1.5">
                              <Stethoscope className="h-3.5 w-3.5 text-[var(--volt-text)]" />
                              {doc.doctor_name}
                            </span>
                            <span className="font-mono-id text-[11px] text-[var(--text-muted)]">
                              {doc.doctor_id}
                            </span>
                          </div>
                          <div className="mt-1 text-[var(--text-secondary)]">
                            {doc.specialization} · {doc.department_name}
                          </div>
                          <div className="mt-2 flex items-center justify-between">
                            <span className="font-mono-id text-[11px] text-[var(--text-muted)]">
                              FEE: ₹{doc.consultation_fee}
                            </span>
                            <button
                              type="button"
                              onClick={() =>
                                void sendMessage(`Check available slots for ${doc.doctor_name} tomorrow`)
                              }
                              className="inline-flex items-center gap-0.5 font-mono-id text-[11px] font-bold uppercase text-[var(--volt-text)] hover:underline"
                            >
                              Check slots <ArrowUpRight className="h-3 w-3" />
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {/* Structured Available Slots */}
                  {msg.structured_data?.slots && msg.structured_data.slots.length > 0 && (
                    <div className="flex max-h-64 flex-wrap gap-2 overflow-y-auto pt-1">
                      {msg.structured_data.slots.map((slot) => (
                        <button
                          key={slot.schedule_id}
                          type="button"
                          onClick={() =>
                            void sendMessage(
                              `Book ${slot.schedule_id} with ${slot.doctor_name}`
                            )
                          }
                          className="inline-flex items-center gap-1.5 border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs hover:border-[var(--volt-text)]"
                        >
                          <Calendar className="h-3 w-3 text-[var(--volt-text)]" />
                          <span>{slot.doctor_name}</span>
                          <span className="font-mono-id text-[11px] text-[var(--text-muted)]">
                            {slot.schedule_date} {slot.start_time}
                          </span>
                        </button>
                      ))}
                    </div>
                  )}

                  {/* Interactive Confirmation Action Card */}
                  {msg.requires_confirmation && msg.pending_confirmation && (
                    <div className="border border-amber-500/50 bg-amber-500/10 p-3 text-xs">
                      <div className="flex items-center gap-2 font-mono-id font-bold uppercase text-amber-600 dark:text-amber-300">
                        <ShieldAlert className="h-4 w-4" />
                        Confirmation Required Before Saving
                      </div>
                      <div className="mt-2 flex gap-2">
                        <button
                          type="button"
                          disabled={streaming}
                          onClick={() => void sendMessage("yes")}
                          className="volt-btn inline-flex items-center gap-1.5 px-3 py-1.5 font-mono-id text-xs font-bold uppercase disabled:opacity-50"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Confirm &amp; Execute
                        </button>
                        <button
                          type="button"
                          disabled={streaming}
                          onClick={() => void sendMessage("no")}
                          className="inline-flex items-center gap-1.5 border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5 font-mono-id text-xs uppercase text-[var(--text-secondary)] hover:border-[var(--border-strong)] disabled:opacity-50"
                        >
                          <XCircle className="h-3.5 w-3.5" />
                          Cancel
                        </button>
                      </div>
                    </div>
                  )}
                </div>

                {msg.sender === "user" && (
                  <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center border border-[var(--border-subtle)] bg-[var(--bg-elevated)] text-[var(--text-secondary)]">
                    <User className="h-4 w-4" />
                  </div>
                )}
              </motion.div>
            ))}
            <div ref={endRef} />
          </div>

          {error && (
            <div className="mx-5 mb-2 border border-rose-500/35 bg-rose-500/10 px-3 py-2 font-mono-id text-xs text-rose-500">
              {error}
            </div>
          )}

          {/* Composer */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void sendMessage(input);
            }}
            className="flex items-center gap-3 border-t border-[var(--border-subtle)] bg-[var(--bg-surface)] px-5 py-3"
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about cardiologists, tomorrow's slots, or book/cancel an appointment..."
              disabled={streaming}
              className="editorial-input flex-1 text-sm disabled:opacity-60"
            />
            <button
              type="submit"
              disabled={streaming || !input.trim()}
              className="volt-btn inline-flex items-center gap-2 px-5 py-2.5 font-mono-id text-xs font-bold uppercase tracking-wider disabled:opacity-40"
            >
              <Send className="h-3.5 w-3.5" />
              {streaming ? "Running..." : "Send"}
            </button>
          </form>
        </div>

        {/* Real-Time Agent Observability Panel */}
        <aside className="surface-card flex flex-col gap-5 p-5 lg:col-span-4">
          <div>
            <div className="flex items-center gap-2 font-mono-id text-[11px] font-bold uppercase tracking-[0.18em] text-[var(--volt-text)]">
              <Cpu className="h-3.5 w-3.5" />
              Live Agent Pipeline
            </div>
            <p className="mt-1 text-xs text-[var(--text-muted)]">
              Concise execution trace from LangGraph supervisor and tools.
            </p>
          </div>

          <AgentTopologyPanel
            activeSteps={
              liveSteps.length > 0
                ? liveSteps
                : messages[messages.length - 1]?.execution_trace ?? []
            }
          />

          <div>
            <div className="flex items-center gap-2 font-mono-id text-[11px] font-bold uppercase tracking-[0.18em] text-[var(--text-muted)]">
              <Wrench className="h-3.5 w-3.5 text-[var(--volt-text)]" />
              Tool Calls
            </div>
            <div className="mt-2 space-y-1.5">
              {(liveTools.length > 0
                ? liveTools
                : messages[messages.length - 1]?.tool_calls ?? []
              ).map((tc, i) => (
                <div
                  key={`${tc.tool}-${i}`}
                  className="flex items-center justify-between border border-[var(--border-subtle)] px-2.5 py-2 text-xs"
                >
                  <span className="font-mono-id text-[11px]">{tc.tool}</span>
                  <span
                    className={`px-1.5 py-0.5 font-mono-id text-[10px] font-bold ${
                      tc.ok
                        ? "bg-[var(--volt)] text-[var(--volt-ink)]"
                        : "bg-rose-500/20 text-rose-500"
                    }`}
                  >
                    {tc.ok ? "OK" : tc.error_code ?? "ERR"}
                  </span>
                </div>
              ))}
            </div>
          </div>

          <div className="mt-auto border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3 font-mono-id text-[11px] text-[var(--text-muted)]">
            <div className="flex items-center gap-1.5 font-bold uppercase text-[var(--text-primary)]">
              <Clock className="h-3.5 w-3.5 text-[var(--volt-text)]" />
              OPD Consultation Window
            </div>
            <div className="mt-1">09:00 – 12:30 (30-min slots)</div>
          </div>
        </aside>
      </div>
    </div>
  );
}

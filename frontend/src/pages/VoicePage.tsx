import { useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowUpRight,
  AudioLines,
  CalendarCheck,
  CheckCircle2,
  Cpu,
  Mic,
  MicOff,
  PhoneCall,
  PhoneOff,
  Send,
  ShieldAlert,
  Volume2,
  Wrench,
  XCircle,
} from "lucide-react";
import { motion } from "framer-motion";
import {
  AgentTopologyPanel,
  EDITORIAL_EASE,
  ToolkitRow,
  VoiceOrbVisualizer,
} from "../components/MotionPrimitives";
import { useAuth } from "../hooks/useAuth";
import { useVoiceAgent } from "../hooks/useVoiceAgent";

const VOICE_PROMPTS = [
  "Find all cardiologists",
  "Which doctors are available tomorrow?",
  "What are the hospital visiting hours?",
  "Which doctor has the earliest available slot?",
];

const DOCTOR_VOICE_PROMPTS = [
  "Schedule my appointments tomorrow",
  "Create my slots for December 20",
  "Show my schedule",
  "Show my booked appointments",
];

function getVoiceSessionId(): string {
  const existing = localStorage.getItem("medflow_chat_session");
  if (existing) return existing;
  const created = `voice_${crypto.randomUUID().slice(0, 12)}`;
  localStorage.setItem("medflow_chat_session", created);
  return created;
}

export function VoicePage() {
  const { session, openAuthModal } = useAuth();
  const [sessionId] = useState(getVoiceSessionId);
  const [textInput, setTextInput] = useState("");

  const {
    connectionState,
    engineMode,
    setEngineMode,
    selectedVoice,
    setSelectedVoice,
    presetVoices,
    muted,
    setMuted,
    isSpeaking,
    micLevel,
    transcripts,
    agentSteps,
    toolCalls,
    pendingConfirmation,
    bookedNotice,
    error,
    connect,
    disconnect,
    sendTextTurn,
    flushSpeechTurn,
  } = useVoiceAgent(sessionId);

  const isConnected = connectionState === "connected";

  return (
    <div className="space-y-6">
          <div className="flex flex-col justify-between gap-4 border-b border-[var(--border-subtle)] pb-5 sm:flex-row sm:items-end">
        <div>
          <div className="font-mono-id text-[11px] uppercase tracking-[0.2em] text-[var(--volt-text)]">
            / 02 — GEMINI 4 LIVE VOICE STUDIO
          </div>
          <h1 className="font-display mt-2 text-3xl font-bold uppercase tracking-tight sm:text-4xl">
            Voice-to-Voice Agents
          </h1>
        </div>
        <div className="font-mono-id text-xs text-[var(--text-muted)]">
          {session?.role === "doctor"
            ? `SIGNED IN: ${session.doctor_name} (${session.doctor_id})`
            : "24KHZ BIDIRECTIONAL PCM • LANGGRAPH REAL-TIME ROUTING"}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Main Voice Studio */}
        <section className="surface-card flex flex-col justify-between overflow-hidden lg:col-span-8">
          {/* Top Bar */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] px-5 py-4">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center bg-[var(--volt)] text-[var(--volt-ink)]">
                <AudioLines className="h-5 w-5" />
              </div>
              <div>
                <h2 className="font-display text-sm font-bold uppercase tracking-tight">
                  Hospital Voice Coordinator
                </h2>
                <p className="font-mono-id text-[11px] text-[var(--text-muted)]">
                  gemini-4-live + LangGraph SQLite tools
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="Voice Engine"
                disabled={isConnected}
                value={engineMode}
                onChange={(e) => setEngineMode(e.target.value as "gemini-live" | "browser-fallback")}
                className="border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-mono-id text-xs outline-none focus:border-[var(--volt-text)] disabled:opacity-60"
              >
                <option value="gemini-live">Gemini 4 Live (24kHz PCM)</option>
                <option value="browser-fallback">Browser Speech Fallback</option>
              </select>

              <select
                aria-label="Voice Persona"
                disabled={isConnected || engineMode !== "gemini-live"}
                value={selectedVoice}
                onChange={(e) => setSelectedVoice(e.target.value)}
                className="border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-mono-id text-xs outline-none focus:border-[var(--volt-text)] disabled:opacity-60"
              >
                {presetVoices.map((v) => (
                  <option key={v} value={v}>
                    Voice: {v}
                  </option>
                ))}
              </select>

              {!session && (
                <button
                  type="button"
                  onClick={openAuthModal}
                  className="border border-[var(--border-subtle)] px-3 py-1.5 font-mono-id text-xs font-medium uppercase tracking-wider text-[var(--volt-text)] hover:border-[var(--border-strong)]"
                >
                  Verify Identity
                </button>
              )}
            </div>
          </div>

          {/* Acoustic Visualizer & Call Controls */}
          <div className="relative overflow-hidden border-b border-[var(--border-subtle)] bg-gradient-to-b from-[var(--volt)]/5 via-transparent to-transparent px-6 py-8">
            <div className="flex flex-col items-center justify-center text-center">
              <VoiceOrbVisualizer
                isConnected={isConnected}
                isSpeaking={isSpeaking}
                micLevel={micLevel}
              />

              <div className="mt-4 font-mono-id text-xs uppercase tracking-wider text-[var(--text-secondary)]">
                {connectionState === "connecting" && "ESTABLISHING LIVE VOICE CHANNEL..."}
                {connectionState === "connected" &&
                  (isSpeaking
                    ? "MEDFLOW VOICE AI SPEAKING — INTERRUPT ANYTIME"
                    : muted
                    ? "MICROPHONE MUTED — UNMUTE OR TYPE BELOW"
                    : "LISTENING — SPEAK NATURALLY ABOUT DOCTORS OR BOOKINGS")}
                {connectionState === "idle" &&
                  "READY — START LIVE VOICE CALL WITH HOSPITAL MULTI-AGENT ENGINE"}
                {connectionState === "error" && "VOICE CONNECTION INTERRUPTED"}
              </div>

              <div className="mt-5 flex flex-wrap items-center justify-center gap-3">
                {!isConnected ? (
                  <motion.button
                    whileHover={{ y: -2 }}
                    whileTap={{ scale: 0.98 }}
                    type="button"
                    disabled={connectionState === "connecting"}
                    onClick={() => void connect()}
                    className="volt-btn inline-flex items-center gap-2 px-6 py-3 font-mono-id text-xs font-bold uppercase tracking-[0.14em] disabled:opacity-60"
                  >
                    <PhoneCall className="h-4 w-4" />
                    {connectionState === "connecting" ? "Connecting..." : "Start Voice Call"}
                  </motion.button>
                ) : (
                  <>
                    <button
                      type="button"
                      onClick={() => setMuted(!muted)}
                      className={`inline-flex items-center gap-2 border px-4 py-2.5 font-mono-id text-xs font-medium uppercase tracking-wider ${
                        muted
                          ? "border-amber-500/50 bg-amber-500/10 text-amber-600 dark:text-amber-300"
                          : "border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-primary)]"
                      }`}
                    >
                      {muted ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
                      {muted ? "Unmute Mic" : "Mute Mic"}
                    </button>

                    {engineMode === "gemini-live" && (
                      <button
                        type="button"
                        onClick={flushSpeechTurn}
                        className="inline-flex items-center gap-2 border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-2.5 font-mono-id text-xs font-medium uppercase tracking-wider hover:border-[var(--border-strong)]"
                      >
                        <Volume2 className="h-4 w-4 text-[var(--volt-text)]" />
                        Send Turn
                      </button>
                    )}

                    <button
                      type="button"
                      onClick={disconnect}
                      className="inline-flex items-center gap-2 bg-rose-600 px-4 py-2.5 font-mono-id text-xs font-bold uppercase tracking-wider text-white hover:bg-rose-700"
                    >
                      <PhoneOff className="h-4 w-4" />
                      End Call
                    </button>
                  </>
                )}
              </div>

              {error && (
                <div className="mt-4 flex flex-wrap items-center justify-center gap-3 border border-rose-500/35 bg-rose-500/10 px-4 py-2.5 font-mono-id text-xs text-rose-500">
                  <span>{error}</span>
                  {engineMode === "gemini-live" && (
                    <button
                      type="button"
                      onClick={() => void connect("browser-fallback")}
                      className="bg-[var(--bg-surface)] px-2.5 py-1 font-semibold text-[var(--text-primary)] underline"
                    >
                      Switch to Browser Speech Fallback
                    </button>
                  )}
                </div>
              )}
            </div>
          </div>

          {/* Confirmed Database Mutation Banner */}
          {bookedNotice && (
            <div className="mx-5 mt-4 flex flex-wrap items-center justify-between gap-3 border border-[var(--volt-text)] bg-[var(--volt)] p-3.5 text-xs text-[var(--volt-ink)]">
              <div className="flex items-center gap-2 font-mono-id font-bold uppercase">
                <CalendarCheck className="h-4 w-4" />
                <span>
                  {bookedNotice.message}
                  {bookedNotice.appointment_id ? ` (ID: ${bookedNotice.appointment_id})` : ""}
                </span>
              </div>
              <Link
                to={bookedNotice.appointment_id ? "/appointments" : "/doctors"}
                className="inline-flex items-center gap-1 bg-[#070809] px-3 py-1.5 font-mono-id text-[11px] font-bold uppercase text-[var(--volt)]"
              >
                {bookedNotice.appointment_id ? "View Bookings" : "View Schedule"} <ArrowUpRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          )}

          {/* Pending Confirmation Card */}
          {pendingConfirmation && (
            <div className="mx-5 mt-4 border border-amber-500/50 bg-amber-500/10 p-4 text-xs">
              <div className="flex items-center gap-2 font-mono-id font-bold uppercase text-amber-600 dark:text-amber-300">
                <ShieldAlert className="h-4 w-4" />
                Confirm Appointment Action (Say &quot;yes&quot; or click Confirm)
              </div>
              <p className="mt-1 text-[var(--text-secondary)]">{pendingConfirmation.message}</p>
              <div className="mt-3 flex gap-2">
                <button
                  type="button"
                  onClick={() => void sendTextTurn("yes")}
                  className="volt-btn inline-flex items-center gap-1.5 px-3.5 py-1.5 font-mono-id text-xs font-bold uppercase"
                >
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Confirm &amp; Execute
                </button>
                <button
                  type="button"
                  onClick={() => void sendTextTurn("no")}
                  className="inline-flex items-center gap-1.5 border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 py-1.5 font-mono-id text-xs uppercase"
                >
                  <XCircle className="h-3.5 w-3.5" />
                  Cancel
                </button>
              </div>
            </div>
          )}

          {/* Live Transcript Feed */}
          <div data-lenis-prevent className="max-h-80 flex-1 space-y-3 overflow-y-auto p-5">
            {transcripts.length === 0 ? (
              <div>
                <div className="mb-2 font-mono-id text-[11px] uppercase tracking-[0.16em] text-[var(--text-muted)]">
                  {isConnected
                    ? "SPEAK INTO MICROPHONE OR TAP A QUICK PROMPT:"
                    : "QUICK VOICE PROMPTS — TAP TO PREFILL & CONNECT:"}
                </div>
                <div className="border-t border-[var(--border-subtle)]">
                  {(session?.role === "doctor" ? DOCTOR_VOICE_PROMPTS : VOICE_PROMPTS).map((p, idx) => (
                    <ToolkitRow
                      key={p}
                      index={String(idx + 1).padStart(2, "0")}
                      title={p}
                      badge={isConnected ? "SEND ↗" : "CONNECT ↗"}
                      onClick={() => {
                        if (isConnected) {
                          void sendTextTurn(p);
                        } else {
                          setTextInput(p);
                          void connect();
                        }
                      }}
                    />
                  ))}
                </div>
              </div>
            ) : (
              transcripts.map((t) => (
                <motion.div
                  key={t.id}
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.25, ease: EDITORIAL_EASE }}
                  className={`px-4 py-3 text-xs ${
                    t.speaker === "user"
                      ? "ml-auto max-w-[82%] bg-[var(--volt)] font-medium text-[var(--volt-ink)]"
                      : t.speaker === "system"
                      ? "mx-auto max-w-md border border-[var(--border-subtle)] bg-[var(--bg-elevated)] text-center font-mono-id text-[var(--text-muted)]"
                      : "mr-auto max-w-[85%] border border-[var(--border-subtle)] bg-[var(--bg-elevated)]"
                  }`}
                >
                  <div className="mb-1 flex items-center justify-between gap-4 font-mono-id text-[10px] uppercase opacity-75">
                    <span className="font-bold">
                      {t.speaker === "user" ? "You" : t.speaker === "agent" ? "MedFlow Voice" : "System"}
                    </span>
                    <span>{t.timestamp}</span>
                  </div>
                  <div className="leading-relaxed">{t.text}</div>
                </motion.div>
              ))
            )}
          </div>

          {/* Optional Text Turn Injector during Live Call */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!textInput.trim()) return;
              void sendTextTurn(textInput);
              setTextInput("");
            }}
            className="flex items-center gap-3 border-t border-[var(--border-subtle)] bg-[var(--bg-surface)] px-5 py-3"
          >
            <input
              type="text"
              disabled={!isConnected}
              value={textInput}
              onChange={(e) => setTextInput(e.target.value)}
              placeholder={
                isConnected
                  ? "Type a message or Patient ID into the live voice call..."
                  : "Start voice call to enable live conversation..."
              }
              className="editorial-input flex-1 text-sm disabled:opacity-50"
            />
            <button
              type="submit"
              disabled={!isConnected || !textInput.trim()}
              className="volt-btn inline-flex items-center gap-1.5 px-4 py-2.5 font-mono-id text-xs font-bold uppercase tracking-wider disabled:opacity-40"
            >
              <Send className="h-3.5 w-3.5" />
              Send
            </button>
          </form>
        </section>

        {/* Real-Time Agent Execution Telemetry */}
        <aside className="surface-card flex flex-col gap-5 p-5 lg:col-span-4">
          <div>
            <div className="flex items-center gap-2 font-mono-id text-[11px] font-bold uppercase tracking-[0.18em] text-[var(--volt-text)]">
              <Cpu className="h-3.5 w-3.5" />
              Voice Agent Routing
            </div>
            <p className="mt-1 text-xs text-[var(--text-muted)]">
              Live execution status across all 7 LangGraph hospital agents.
            </p>
          </div>

          <AgentTopologyPanel activeSteps={agentSteps} />

          <div>
            <div className="flex items-center gap-2 font-mono-id text-[11px] font-bold uppercase tracking-[0.18em] text-[var(--text-muted)]">
              <Wrench className="h-3.5 w-3.5 text-[var(--volt-text)]" />
              Database Tools
            </div>
            <div className="mt-2 space-y-1.5">
              {toolCalls.length === 0 ? (
                <div className="border border-[var(--border-subtle)] px-3 py-2 font-mono-id text-[11px] text-[var(--text-muted)]">
                  Awaiting live voice tool invocation...
                </div>
              ) : (
                toolCalls.map((tc, i) => (
                  <div
                    key={`${tc.tool}-${i}`}
                    className="flex items-center justify-between border border-[var(--border-subtle)] px-2.5 py-1.5 text-xs"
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
                ))
              )}
            </div>
          </div>
        </aside>
      </div>
    </div>
  );
}

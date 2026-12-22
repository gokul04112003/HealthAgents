import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Activity,
  ArrowDown,
  ArrowUpRight,
  AudioLines,
  Bot,
  Check,
  Clock,
  MessageSquare,
  RefreshCw,
} from "lucide-react";
import { motion } from "framer-motion";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AnimatedCounter,
  EDITORIAL_EASE,
  EditorialMarquee,
  EditorialReveal,
  HairlineRule,
  ToolkitRow,
} from "../components/MotionPrimitives";
import { useAuth } from "../hooks/useAuth";
import { hospitalApi } from "../services/api";
import type {
  ActivityEvent,
  AnalyticsData,
  AvailableDoctorGroup,
  WhatsAppNotificationItem,
  WhatsAppSummary,
} from "../types/hospital";

export function DashboardPage() {
  const { session, openAuthModal } = useAuth();
  const [analytics, setAnalytics] = useState<AnalyticsData | null>(null);
  const [availableToday, setAvailableToday] = useState<AvailableDoctorGroup[]>([]);
  const [activity, setActivity] = useState<ActivityEvent[]>([]);
  const [waSummary, setWaSummary] = useState<WhatsAppSummary | null>(null);
  const [waNotifications, setWaNotifications] = useState<WhatsAppNotificationItem[]>([]);
  const [retryingId, setRetryingId] = useState<string | null>(null);
  const [waError, setWaError] = useState<string | null>(null);
  const [quickPrompt, setQuickPrompt] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();

  const loadWhatsApp = async () => {
    try {
      setWaError(null);
      if (session?.role === "staff") {
        const data = await hospitalApi.getWhatsAppNotifications({ limit: 15 });
        setWaSummary(data.summary);
        setWaNotifications(data.notifications);
      } else {
        const summary = await hospitalApi.getWhatsAppSummary();
        setWaSummary(summary);
        setWaNotifications([]);
      }
    } catch {
      // Non-fatal for main dashboard load
    }
  };

  const loadDashboard = async () => {
    try {
      setLoading(true);
      setError(null);
      const [stats, act] = await Promise.all([
        hospitalApi.getAnalytics(),
        hospitalApi.getActivity(6),
      ]);
      setAnalytics(stats);
      setActivity(act);

      const targetDate = stats.summary.today_date ?? new Date().toISOString().slice(0, 10);
      const avail = await hospitalApi.getAvailableDoctors(targetDate, false).catch(() => []);
      setAvailableToday(avail);
      await loadWhatsApp();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadDashboard();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    void loadWhatsApp();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.role]);

  const handleRetryNotification = async (notificationId: string) => {
    try {
      setRetryingId(notificationId);
      setWaError(null);
      await hospitalApi.retryWhatsAppNotification(notificationId);
      await loadWhatsApp();
    } catch (err) {
      setWaError(err instanceof Error ? err.message : "Failed to retry notification");
    } finally {
      setRetryingId(null);
    }
  };

  const handleQuickAsk = (e: React.FormEvent) => {
    e.preventDefault();
    if (!quickPrompt.trim()) return;
    navigate(`/assistant?q=${encodeURIComponent(quickPrompt.trim())}`);
  };

  if (loading) {
    return (
      <div className="space-y-8">
        <div className="h-56 animate-pulse border border-[var(--border-subtle)] bg-[var(--bg-surface)]" />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-28 animate-pulse border border-[var(--border-subtle)] bg-[var(--bg-surface)]" />
          ))}
        </div>
      </div>
    );
  }

  if (error || !analytics) {
    return (
      <div className="surface-card flex flex-col items-start gap-4 p-8 text-sm text-rose-500">
        <div className="font-mono-id uppercase tracking-wider">{error ?? "Unable to load hospital telemetry."}</div>
        <button
          type="button"
          onClick={() => void loadDashboard()}
          className="volt-btn px-4 py-2 font-mono-id text-xs font-bold uppercase tracking-wider"
        >
          Retry Connection
        </button>
      </div>
    );
  }

  const s = analytics.summary;
  const pillars = [
    {
      idx: "[01]",
      title: "THE ORCHESTRATOR",
      copy: "Seven specialized LangGraph agents classify intent, validate hospital schedules, and protect private patient records across every natural-language turn.",
    },
    {
      idx: "[02]",
      title: "LIVE AVAILABILITY",
      copy: "Atomic SQLite slot inspection eliminates double bookings and resolves relative dates like today, tomorrow, or next available cardiology opening.",
    },
    {
      idx: "[03]",
      title: "VOICE & CONFIRMATION",
      copy: "Gemini 4 Live bidirectional 24kHz PCM voice agents coordinate bookings hands-free while enforcing human confirmation before database writes.",
    },
  ];

  const capabilities = [
    "MULTI-AGENT ROUTING",
    "ZERO DOUBLE BOOKINGS",
    "24KHZ VOICE STREAMING",
    "PATIENT AUTH GUARD",
    "ATOMIC TRANSACTIONS",
    "AUDIT TELEMETRY",
  ];

  return (
    <div className="space-y-16 pb-12">
      {/* 1. ARCHITECTURAL EDITORIAL HERO */}
      <section className="pt-2 sm:pt-6">
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.55, ease: EDITORIAL_EASE }}
          className="flex items-center gap-2 font-mono-id text-[11px] uppercase tracking-[0.2em] text-[var(--volt-text)]"
        >
          <span>/ MULTI-AGENT CLINICAL OPERATING SYSTEM</span>
        </motion.div>

        <motion.h1
          initial={{ opacity: 0, y: 28 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.75, delay: 0.05, ease: EDITORIAL_EASE }}
          className="font-display mt-4 text-5xl font-bold uppercase leading-[0.88] tracking-[-0.04em] text-[var(--text-primary)] sm:text-7xl lg:text-[6.25rem]"
        >
          MEDFLOW
          <br />
          CLINICAL{" "}
          <span className="text-[var(--volt-text)]">AI.</span>
        </motion.h1>

        <motion.div
          initial={{ opacity: 0, y: 18 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.65, delay: 0.14, ease: EDITORIAL_EASE }}
          className="mt-8 flex flex-col justify-between gap-6 border-t border-[var(--border-subtle)] pt-6 sm:flex-row sm:items-end"
        >
          <div className="max-w-lg space-y-4">
            <p className="text-sm leading-relaxed text-[var(--text-secondary)] sm:text-base">
              Intelligent Hospital Appointment Management — routing natural speech and text into
              verified SQLite schedules with zero conflicts.
            </p>
            <div className="flex flex-wrap items-center gap-4">
              <a
                href="#clinical-overview"
                className="inline-flex items-center gap-1.5 font-mono-id text-[11px] uppercase tracking-[0.18em] text-[var(--text-muted)] transition hover:text-[var(--volt-text)]"
              >
                <ArrowDown className="h-3.5 w-3.5" />
                Scroll to Explore
              </a>
              <Link
                to="/voice"
                className="volt-btn group inline-flex items-center gap-1.5 px-3.5 py-1.5 font-mono-id text-[11px] font-bold uppercase tracking-wider"
              >
                <AudioLines className="h-3.5 w-3.5" />
                Launch Voice Agent
                <ArrowUpRight className="h-3.5 w-3.5 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />
              </Link>
            </div>
          </div>

          <div className="text-left sm:text-right">
            <div className="font-mono-id text-[11px] uppercase tracking-[0.16em] text-[var(--text-muted)]">
              LIVE HOSPITAL SCHEDULE WINDOW
            </div>
            <div className="mt-1 font-mono-id text-xs font-semibold uppercase tracking-widest text-[var(--text-primary)]">
              {s.today_date ?? "TODAY"} • 09:00 — 12:30 OPD
            </div>
          </div>
        </motion.div>
      </section>

      {/* 2. CONTINUOUS KINETIC MARQUEE */}
      <EditorialMarquee
        items={[
          `${s.total_departments} DEPARTMENTS`,
          `${s.total_doctors} DOCTORS ACTIVE`,
          `${s.available_schedule_slots} OPEN SLOTS`,
          "GEMINI 4 LIVE VOICE",
          "LANGGRAPH 7-AGENT SYSTEM",
          "ZERO DOUBLE BOOKINGS",
        ]}
      />

      {/* 3. / ABOUT + 3-COLUMN INDEXED PILLARS */}
      <section id="clinical-overview" className="space-y-10">
        <EditorialReveal>
          <div className="font-mono-id text-[11px] uppercase tracking-[0.2em] text-[var(--volt-text)]">
            / SYSTEM ARCHITECTURE
          </div>
          <p className="font-serif-editorial mt-4 max-w-4xl text-3xl leading-[1.18] tracking-tight text-[var(--text-primary)] sm:text-5xl">
            Seven autonomous agents working in lockstep over live clinical records — turning
            everyday natural language into confirmed, conflict-free patient appointments.
          </p>
        </EditorialReveal>

        <HairlineRule />

        <div className="grid grid-cols-1 divide-y divide-[var(--border-subtle)] md:grid-cols-3 md:divide-x md:divide-y-0">
          {pillars.map((pillar, i) => (
            <EditorialReveal
              key={pillar.idx}
              delay={i * 0.08}
              className="py-6 md:px-6 md:first:pl-0 md:last:pr-0"
            >
              <div className="font-mono-id text-xs text-[var(--text-muted)]">{pillar.idx}</div>
              <h2 className="font-display mt-3 text-lg font-bold uppercase tracking-tight">
                {pillar.title}
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-[var(--text-secondary)]">
                {pillar.copy}
              </p>
            </EditorialReveal>
          ))}
        </div>
      </section>

      {/* 4. / LIVE TOOLKIT SPLIT — DOCTORS LIST + SIGNATURE ELECTRIC VOLT TELEMETRY BLOCK */}
      <section className="space-y-8">
        <EditorialReveal className="flex flex-col justify-between gap-4 border-b border-[var(--border-subtle)] pb-6 md:flex-row md:items-end">
          <div>
            <div className="font-mono-id text-[11px] uppercase tracking-[0.2em] text-[var(--volt-text)]">
              / LIVE ROSTER &amp; TELEMETRY
            </div>
            <h2 className="font-display mt-2 text-4xl font-bold uppercase tracking-tight sm:text-5xl">
              THE CLINICAL TOOLKIT
            </h2>
          </div>
          <p className="max-w-xs font-mono-id text-xs leading-relaxed text-[var(--text-muted)]">
            Real-time doctor schedules synchronized directly with <code className="text-[var(--text-primary)]">hospital.db</code>.
          </p>
        </EditorialReveal>

        <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
          {/* Left: Interactive Hairline Roster Rows */}
          <div className="lg:col-span-7">
            <div className="mb-3 font-mono-id text-[11px] uppercase tracking-[0.18em] text-[var(--text-muted)]">
              AVAILABLE DOCTORS TODAY ({availableToday.length})
            </div>

            {availableToday.length === 0 ? (
              <div className="border-y border-[var(--border-subtle)] py-8 font-mono-id text-xs text-[var(--text-muted)]">
                NO OPEN SLOTS REMAINING FOR {s.today_date ?? "TODAY"} — CHECK UPCOMING DATES IN DOCTORS DIRECTORY.
              </div>
            ) : (
              <div className="border-t border-[var(--border-subtle)]">
                {availableToday.map((doc, idx) => (
                  <ToolkitRow
                    key={doc.doctor_id}
                    index={String(idx + 1).padStart(2, "0")}
                    title={`${doc.doctor_name} — ${doc.specialization}`}
                    subtitle={`${doc.department_name ?? "Hospital"} · Earliest: ${doc.earliest_slot?.start_time ?? doc.available_slots[0]?.start_time ?? "Flexible"} (${doc.doctor_id})`}
                    badge={`${doc.available_slots.length} SLOTS`}
                    onClick={() => navigate("/doctors")}
                  />
                ))}
              </div>
            )}

            <div className="mt-5 flex flex-wrap gap-3">
              <Link
                to="/doctors"
                className="group inline-flex items-center gap-1.5 border border-[var(--border-subtle)] px-4 py-2 font-mono-id text-xs uppercase tracking-wider text-[var(--text-primary)] transition hover:border-[var(--border-strong)]"
              >
                Explore All Doctors
                <ArrowUpRight className="h-3.5 w-3.5 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />
              </Link>
              <Link
                to="/appointments"
                className="group inline-flex items-center gap-1.5 border border-[var(--border-subtle)] px-4 py-2 font-mono-id text-xs uppercase tracking-wider text-[var(--text-primary)] transition hover:border-[var(--border-strong)]"
              >
                Manage Bookings
                <ArrowUpRight className="h-3.5 w-3.5 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />
              </Link>
            </div>
          </div>

          {/* Right: Signature Electric Volt Metric Block + Channels Card */}
          <div className="space-y-6 lg:col-span-5">
            <motion.div
              whileHover={{ y: -3 }}
              transition={{ duration: 0.3, ease: EDITORIAL_EASE }}
              className="bg-[var(--volt)] p-6 text-[var(--volt-ink)] shadow-lg sm:p-7"
            >
              <div className="flex items-center justify-between">
                <span className="font-mono-id text-[11px] font-bold uppercase tracking-[0.2em]">
                  LIVE TELEMETRY
                </span>
                <span className="font-mono-id border border-[#070809]/30 px-2 py-0.5 text-[10px] font-bold uppercase">
                  SQLITE TRUTH
                </span>
              </div>

              <div className="mt-6 grid grid-cols-2 gap-5 border-y border-[#070809]/20 py-5">
                <div>
                  <div className="font-mono-id text-[10px] uppercase tracking-wider opacity-75">
                    PATIENTS
                  </div>
                  <div className="font-display mt-1 text-4xl font-bold tracking-tight">
                    <AnimatedCounter value={s.total_patients ?? 0} />
                  </div>
                </div>
                <div>
                  <div className="font-mono-id text-[10px] uppercase tracking-wider opacity-75">
                    DOCTORS
                  </div>
                  <div className="font-display mt-1 text-4xl font-bold tracking-tight">
                    <AnimatedCounter value={s.total_doctors} />
                  </div>
                </div>
                <div>
                  <div className="font-mono-id text-[10px] uppercase tracking-wider opacity-75">
                    OPEN SLOTS
                  </div>
                  <div className="font-display mt-1 text-4xl font-bold tracking-tight">
                    <AnimatedCounter value={s.available_schedule_slots} />
                  </div>
                </div>
                <div>
                  <div className="font-mono-id text-[10px] uppercase tracking-wider opacity-75">
                    BOOKED
                  </div>
                  <div className="font-display mt-1 text-4xl font-bold tracking-tight">
                    <AnimatedCounter value={s.appointments_by_status["Booked"] ?? s.total_appointments} />
                  </div>
                </div>
              </div>

              <div className="mt-5 flex flex-wrap gap-2">
                {capabilities.map((cap) => (
                  <span
                    key={cap}
                    className="border border-[#070809]/30 px-2.5 py-1 font-mono-id text-[10px] font-semibold uppercase tracking-wider"
                  >
                    {cap}
                  </span>
                ))}
              </div>
            </motion.div>

            <div className="surface-card p-6">
              <div className="font-mono-id text-[11px] uppercase tracking-[0.18em] text-[var(--text-muted)]">
                ACTIVE CHANNELS
              </div>
              <div className="mt-3 flex flex-wrap items-baseline gap-x-6 gap-y-2 font-display text-2xl font-bold uppercase tracking-tight">
                <Link to="/voice" className="transition hover:text-[var(--volt-text)]">
                  VOICE PCM
                </Link>
                <Link to="/assistant" className="transition hover:text-[var(--volt-text)]">
                  SSE CHAT
                </Link>
                <Link to="/analytics" className="transition hover:text-[var(--volt-text)]">
                  ANALYTICS
                </Link>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 5. / FEATURED STUDIO — VOICE AGENTS SHOWCASE */}
      <section className="space-y-6">
        <EditorialReveal>
          <div className="font-mono-id text-[11px] uppercase tracking-[0.2em] text-[var(--volt-text)]">
            / FEATURED CAPABILITY
          </div>
        </EditorialReveal>

        <div className="surface-card grid grid-cols-1 overflow-hidden lg:grid-cols-12">
          <div className="flex flex-col justify-between border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)]/60 p-8 lg:col-span-6 lg:border-b-0 lg:border-r">
            <div className="flex items-center justify-between font-mono-id text-[11px] uppercase tracking-widest text-[var(--text-muted)]">
              <span>GEMINI 4 LIVE AUDIO</span>
              <span>24KHZ BIDIRECTIONAL</span>
            </div>

            <div className="my-10 flex items-center justify-center gap-2">
              {[0.38, 0.72, 1, 0.62, 0.9, 0.5, 0.85, 0.44, 0.68, 0.95, 0.54].map((h, idx) => (
                <motion.div
                  key={idx}
                  animate={{ scaleY: [h * 0.35, h, h * 0.4] }}
                  transition={{ duration: 1.6, delay: idx * 0.1, repeat: Infinity, ease: "easeInOut" }}
                  className="h-24 w-2 origin-center bg-[var(--volt)]"
                />
              ))}
            </div>

            <div className="flex items-center justify-between font-mono-id text-xs">
              <span className="text-[var(--text-secondary)]">Natural speech booking &amp; triage</span>
              <span className="bg-[var(--volt)] px-2 py-0.5 text-[10px] font-bold uppercase text-[var(--volt-ink)]">
                REAL-TIME
              </span>
            </div>
          </div>

          <div className="flex flex-col justify-between p-8 lg:col-span-6">
            <div>
              <div className="font-mono-id text-[11px] uppercase tracking-[0.18em] text-[var(--volt-text)]">
                VOICE-TO-VOICE COORDINATOR • LIVE TELEMETRY
              </div>
              <h3 className="font-display mt-3 text-3xl font-bold uppercase tracking-tight sm:text-4xl">
                VOICE AGENTS STUDIO
              </h3>
              <p className="mt-3 text-sm leading-relaxed text-[var(--text-secondary)]">
                Speak naturally to inspect doctor availability, resolve morning or evening time windows, and book verified slots directly inside SQLite with audio confirmation.
              </p>

              <ul className="mt-5 space-y-2 text-xs text-[var(--text-secondary)]">
                {[
                  "Real-time barge-in & voice activity detection",
                  "Direct LangGraph supervisor & database tool execution",
                  "Explicit human confirmation before booking writes",
                ].map((item) => (
                  <li key={item} className="flex items-center gap-2 font-mono-id">
                    <Check className="h-3.5 w-3.5 text-[var(--volt-text)]" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="mt-8 flex flex-wrap gap-3">
              <Link
                to="/voice"
                className="volt-btn group inline-flex items-center gap-2 px-5 py-3 font-mono-id text-xs font-bold uppercase tracking-wider"
              >
                <AudioLines className="h-4 w-4" />
                Open Voice Studio
                <ArrowUpRight className="h-4 w-4 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />
              </Link>
              <Link
                to="/assistant"
                className="inline-flex items-center gap-2 border border-[var(--border-subtle)] px-5 py-3 font-mono-id text-xs font-semibold uppercase tracking-wider hover:border-[var(--border-strong)]"
              >
                <Bot className="h-4 w-4" />
                Open Text Assistant
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* 6. SLOT CHART + AUDIT TELEMETRY LEDGER */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <section className="surface-card p-6 lg:col-span-8">
          <div className="mb-5 flex items-center justify-between border-b border-[var(--border-subtle)] pb-4">
            <div>
              <div className="font-mono-id text-[10px] uppercase tracking-[0.18em] text-[var(--volt-text)]">
                / SLOT UTILIZATION
              </div>
              <h3 className="font-display mt-1 text-lg font-bold uppercase tracking-tight">
                Doctor Capacity Breakdown
              </h3>
            </div>
            <Link
              to="/analytics"
              className="group inline-flex items-center gap-1 font-mono-id text-xs uppercase tracking-wider text-[var(--volt-text)] hover:underline"
            >
              Full Report
              <ArrowUpRight className="h-3.5 w-3.5 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />
            </Link>
          </div>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={analytics.doctor_availability} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border-subtle)" />
                <XAxis dataKey="doctor_name" tick={{ fontSize: 11, fill: "var(--text-muted)" }} />
                <YAxis tick={{ fontSize: 11, fill: "var(--text-muted)" }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "var(--bg-surface)",
                    borderColor: "var(--border-strong)",
                    borderRadius: "0px",
                    fontSize: "12px",
                  }}
                />
                <Bar dataKey="available_slots" name="Available" fill="#10b981" radius={[2, 2, 0, 0]} />
                <Bar dataKey="booked_slots" name="Booked" fill="#d8ff00" radius={[2, 2, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="surface-card p-6 lg:col-span-4">
          <div className="mb-4 flex items-center justify-between border-b border-[var(--border-subtle)] pb-4">
            <div>
              <div className="font-mono-id text-[10px] uppercase tracking-[0.18em] text-[var(--volt-text)]">
                / AUDIT LOG
              </div>
              <h3 className="font-display mt-1 text-lg font-bold uppercase tracking-tight">
                Recent Activity
              </h3>
            </div>
            <Activity className="h-4 w-4 text-[var(--volt-text)]" />
          </div>

          {activity.length === 0 ? (
            <div className="border border-[var(--border-subtle)] bg-[var(--bg-elevated)]/60 p-4 font-mono-id text-xs text-[var(--text-muted)]">
              No mutation audit events recorded yet. Book, reschedule, or update hospital records to stream events here.
            </div>
          ) : (
            <ul className="divide-y divide-[var(--border-subtle)]">
              {activity.map((ev) => (
                <li key={ev.audit_id} className="flex items-start justify-between gap-3 py-3 first:pt-0 last:pb-0">
                  <div>
                    <div className="font-mono-id text-xs font-semibold uppercase text-[var(--text-primary)]">
                      {ev.event_type.replaceAll("_", " ")}
                    </div>
                    <div className="mt-0.5 text-[11px] text-[var(--text-muted)]">
                      <span className="font-mono-id text-[var(--volt-text)]">{ev.entity_id}</span>
                      {ev.details ? ` · ${ev.details}` : ""}
                    </div>
                  </div>
                  <span className="inline-flex shrink-0 items-center gap-1 font-mono-id text-[10px] text-[var(--text-muted)]">
                    <Clock className="h-3 w-3" />
                    {ev.created_at.slice(11, 16)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {/* 6B. / WHATSAPP NOTIFICATION MONITORING */}
      <section className="surface-card p-6">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-4">
          <div>
            <div className="font-mono-id text-[10px] uppercase tracking-[0.18em] text-[var(--volt-text)]">
              / META WHATSAPP CLOUD API
            </div>
            <h3 className="font-display mt-1 text-lg font-bold uppercase tracking-tight">
              WhatsApp Notification Monitoring
            </h3>
          </div>
          <div className="flex items-center gap-2">
            <MessageSquare className="h-4 w-4 text-[var(--volt-text)]" />
            <button
              type="button"
              onClick={() => void loadWhatsApp()}
              className="inline-flex items-center gap-1.5 border border-[var(--border-subtle)] px-3 py-1.5 font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)] hover:border-[var(--border-strong)] hover:text-[var(--text-primary)]"
            >
              <RefreshCw className="h-3 w-3" />
              Refresh
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {(
            [
              { key: "patient", label: "Patient Notification" },
              { key: "doctor", label: "Doctor Notification" },
            ] as const
          ).map(({ key, label }) => {
            const counts = waSummary?.[key] ?? { sent: 0, delivered: 0, read: 0, failed: 0, pending: 0 };
            return (
              <div
                key={key}
                className="border border-[var(--border-subtle)] bg-[var(--bg-elevated)]/50 p-4"
              >
                <div className="font-mono-id text-xs font-semibold uppercase tracking-wider text-[var(--text-primary)]">
                  {label}
                </div>
                <div className="mt-3 grid grid-cols-4 gap-2">
                  <div className="border border-[var(--border-subtle)] p-2.5 text-center">
                    <div className="font-mono-id text-[10px] uppercase text-[var(--text-muted)]">Sent</div>
                    <div className="font-display mt-1 text-xl font-bold text-[var(--text-primary)]">
                      {counts.sent}
                    </div>
                  </div>
                  <div className="border border-[var(--border-subtle)] p-2.5 text-center">
                    <div className="font-mono-id text-[10px] uppercase text-emerald-500">Delivered</div>
                    <div className="font-display mt-1 text-xl font-bold text-emerald-500">
                      {counts.delivered}
                    </div>
                  </div>
                  <div className="border border-[var(--border-subtle)] p-2.5 text-center">
                    <div className="font-mono-id text-[10px] uppercase text-sky-400">Read</div>
                    <div className="font-display mt-1 text-xl font-bold text-sky-400">
                      {counts.read}
                    </div>
                  </div>
                  <div className="border border-[var(--border-subtle)] p-2.5 text-center">
                    <div className="font-mono-id text-[10px] uppercase text-rose-500">Failed</div>
                    <div className="font-display mt-1 text-xl font-bold text-rose-500">
                      {counts.failed}
                    </div>
                  </div>
                </div>
              </div>
            );
          })}
        </div>

        {waError && (
          <div className="mt-4 border border-rose-500/40 bg-rose-500/10 p-3 font-mono-id text-xs text-rose-400">
            {waError}
          </div>
        )}

        {session?.role === "staff" ? (
          <div className="mt-5">
            {waNotifications.length === 0 ? (
              <div className="border border-[var(--border-subtle)] bg-[var(--bg-elevated)]/40 p-4 font-mono-id text-xs text-[var(--text-muted)]">
                No WhatsApp notifications dispatched yet.
              </div>
            ) : (
              <div className="overflow-x-auto border border-[var(--border-subtle)]">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] font-mono-id text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                    <tr>
                      <th className="px-3 py-2.5">Appointment</th>
                      <th className="px-3 py-2.5">Recipient</th>
                      <th className="px-3 py-2.5">Type</th>
                      <th className="px-3 py-2.5">WhatsApp</th>
                      <th className="px-3 py-2.5">Status</th>
                      <th className="px-3 py-2.5">Details</th>
                      <th className="px-3 py-2.5 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {waNotifications.map((item) => (
                      <tr key={item.notification_id} className="hover:bg-[var(--bg-elevated)]/40">
                        <td className="px-3 py-2.5 font-mono-id font-semibold text-[var(--volt-text)]">
                          {item.appointment_id}
                        </td>
                        <td className="px-3 py-2.5 font-mono-id uppercase">
                          {item.recipient_type} ({item.recipient_id})
                        </td>
                        <td className="px-3 py-2.5 font-mono-id text-[var(--text-secondary)]">
                          {item.notification_type.replaceAll("_", " ")}
                        </td>
                        <td className="px-3 py-2.5 font-mono-id text-[var(--text-secondary)]">
                          {item.whatsapp_number || "—"}
                        </td>
                        <td className="px-3 py-2.5">
                          <span
                            className={`inline-block border px-2 py-0.5 font-mono-id text-[10px] uppercase ${
                              item.message_status === "failed"
                                ? "border-rose-500/40 bg-rose-500/10 text-rose-400"
                                : item.message_status === "read"
                                  ? "border-sky-500/40 bg-sky-500/10 text-sky-400"
                                  : item.message_status === "delivered"
                                    ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-400"
                                    : "border-[var(--border-strong)] text-[var(--text-primary)]"
                            }`}
                          >
                            {item.message_status}
                          </span>
                        </td>
                        <td className="max-w-xs truncate px-3 py-2.5 text-[11px] text-[var(--text-muted)]">
                          {item.error_message || item.meta_message_id || "—"}
                        </td>
                        <td className="px-3 py-2.5 text-right">
                          {item.message_status === "failed" ? (
                            <button
                              type="button"
                              disabled={retryingId === item.notification_id}
                              onClick={() => void handleRetryNotification(item.notification_id)}
                              className="inline-flex items-center gap-1 border border-[var(--volt-text)] px-2.5 py-1 font-mono-id text-[10px] font-bold uppercase text-[var(--volt-text)] hover:bg-[var(--volt-text)] hover:text-black disabled:opacity-50"
                            >
                              <RefreshCw
                                className={`h-3 w-3 ${
                                  retryingId === item.notification_id ? "animate-spin" : ""
                                }`}
                              />
                              Retry
                            </button>
                          ) : (
                            <span className="font-mono-id text-[10px] text-[var(--text-muted)]">—</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ) : (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border border-[var(--border-subtle)] bg-[var(--bg-elevated)]/40 p-3.5 text-xs text-[var(--text-secondary)]">
            <span>Sign in as Hospital Staff to inspect individual WhatsApp delivery logs and retry failed messages.</span>
            <button
              type="button"
              onClick={openAuthModal}
              className="border border-[var(--border-strong)] px-3 py-1 font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-primary)] hover:border-[var(--volt-text)]"
            >
              Staff Sign In
            </button>
          </div>
        )}
      </section>

      {/* 7. / QUICK DISPATCH — ARCHITECTURAL FORM TEMPLATE */}
      <section className="grid grid-cols-1 gap-10 border-t border-[var(--border-subtle)] pt-12 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <div className="font-mono-id text-[11px] uppercase tracking-[0.2em] text-[var(--volt-text)]">
            / INSTANT QUERY
          </div>
          <h2 className="font-display mt-3 text-5xl font-bold uppercase leading-[0.9] tracking-[-0.04em] sm:text-6xl">
            ASK
            <br />
            NOW.
          </h2>
          <p className="mt-4 max-w-sm text-sm leading-relaxed text-[var(--text-secondary)]">
            Need a cardiologist tomorrow, doctor schedules, or instant appointment changes? Enter any natural-language request.
          </p>
        </div>

        <form onSubmit={handleQuickAsk} className="space-y-6 lg:col-span-7">
          <div>
            <label
              htmlFor="dashboard-quick-query"
              className="block font-mono-id text-[11px] uppercase tracking-[0.18em] text-[var(--text-muted)]"
            >
              01 / YOUR CLINICAL REQUEST
            </label>
            <input
              id="dashboard-quick-query"
              type="text"
              value={quickPrompt}
              onChange={(e) => setQuickPrompt(e.target.value)}
              placeholder="e.g. Find available cardiologists tomorrow after 10 AM..."
              className="editorial-input mt-1 text-base sm:text-lg"
            />
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <motion.button
              whileHover={{ y: -2 }}
              whileTap={{ scale: 0.98 }}
              type="submit"
              className="volt-btn group inline-flex items-center gap-2 px-6 py-3.5 font-mono-id text-xs font-bold uppercase tracking-[0.16em]"
            >
              <span>DISPATCH TO AI</span>
              <ArrowUpRight className="h-4 w-4 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />
            </motion.button>
            <button
              type="button"
              onClick={() => setQuickPrompt("Which doctor has the earliest available slot?")}
              className="border border-[var(--border-subtle)] px-3.5 py-2 font-mono-id text-[11px] text-[var(--text-secondary)] transition hover:border-[var(--border-strong)] hover:text-[var(--text-primary)]"
            >
              Earliest slot?
            </button>
            <button
              type="button"
              onClick={() => setQuickPrompt("Find all cardiologists.")}
              className="border border-[var(--border-subtle)] px-3.5 py-2 font-mono-id text-[11px] text-[var(--text-secondary)] transition hover:border-[var(--border-strong)] hover:text-[var(--text-primary)]"
            >
              All cardiologists?
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}

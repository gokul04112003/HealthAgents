import { useEffect, useState, type ReactNode } from "react";
import { motion, useScroll, useSpring } from "framer-motion";
import type { AgentStep } from "../types/hospital";

export const EDITORIAL_EASE = [0.16, 1, 0.3, 1] as const;

export function SmoothScrollController() {
  useEffect(() => {
    if (typeof window === "undefined") return;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced) return;

    let targetY = window.scrollY;
    let currentY = window.scrollY;
    let rafId = 0;
    let active = false;

    const hasScrollableAncestor = (el: HTMLElement | null): boolean => {
      let node: HTMLElement | null = el;
      while (node && node !== document.body && node !== document.documentElement) {
        if (node.hasAttribute("data-lenis-prevent")) return true;
        const tag = node.tagName;
        if (tag === "DIALOG" || tag === "TEXTAREA" || tag === "SELECT") return true;
        const style = window.getComputedStyle(node);
        const overflowY = style.overflowY;
        if (
          (overflowY === "auto" || overflowY === "scroll") &&
          node.scrollHeight > node.clientHeight + 2
        ) {
          return true;
        }
        node = node.parentElement;
      }
      return false;
    };

    const tick = () => {
      const diff = targetY - currentY;
      currentY += diff * 0.12;
      window.scrollTo(0, currentY);
      if (Math.abs(diff) > 0.45) {
        rafId = requestAnimationFrame(tick);
      } else {
        window.scrollTo(0, targetY);
        currentY = targetY;
        active = false;
      }
    };

    const onWheel = (e: WheelEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (Math.abs(e.deltaY) < Math.abs(e.deltaX)) return;
      const targetEl = e.target as HTMLElement | null;
      if (hasScrollableAncestor(targetEl)) return;

      e.preventDefault();
      if (!active) {
        currentY = window.scrollY;
        targetY = window.scrollY;
      }
      const maxScroll = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
      const delta = e.deltaMode === 1 ? e.deltaY * 32 : e.deltaY;
      targetY = Math.min(maxScroll, Math.max(0, targetY + delta));

      if (!active) {
        active = true;
        rafId = requestAnimationFrame(tick);
      }
    };

    const syncScroll = () => {
      if (!active) {
        currentY = window.scrollY;
        targetY = window.scrollY;
      }
    };

    window.addEventListener("wheel", onWheel, { passive: false });
    window.addEventListener("scroll", syncScroll, { passive: true });
    return () => {
      window.removeEventListener("wheel", onWheel);
      window.removeEventListener("scroll", syncScroll);
      cancelAnimationFrame(rafId);
    };
  }, []);

  return null;
}

export function ScrollProgressLine() {
  const { scrollYProgress } = useScroll();
  const scaleX = useSpring(scrollYProgress, {
    stiffness: 220,
    damping: 30,
    restDelta: 0.001,
  });

  return (
    <motion.div
      aria-hidden="true"
      style={{ scaleX }}
      className="fixed left-0 right-0 top-0 z-50 h-[2px] origin-left bg-[var(--volt)]"
    />
  );
}

export function AnimatedCounter({ value, duration = 0.75 }: { value: number; duration?: number }) {
  const [display, setDisplay] = useState(0);

  useEffect(() => {
    let raf = 0;
    const start = performance.now();
    const step = (now: number) => {
      const progress = Math.min(1, (now - start) / (duration * 1000));
      const eased = 1 - Math.pow(1 - progress, 4);
      setDisplay(Math.round(value * eased));
      if (progress < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value, duration]);

  return <span>{display}</span>;
}

export function AmbientBackdrop() {
  return (
    <div aria-hidden="true" className="clinical-grid-bg pointer-events-none fixed inset-0 z-0 overflow-hidden">
      <motion.div
        animate={{
          x: [0, 45, -25, 0],
          y: [0, -30, 25, 0],
          scale: [1, 1.08, 0.96, 1],
        }}
        transition={{ duration: 18, repeat: Infinity, ease: "easeInOut" }}
        className="absolute -left-24 -top-20 h-[28rem] w-[28rem] rounded-full bg-[#d8ff00]/10 blur-3xl dark:bg-[#dcff00]/7"
      />
      <motion.div
        animate={{
          x: [0, -40, 24, 0],
          y: [0, 35, -20, 0],
        }}
        transition={{ duration: 22, repeat: Infinity, ease: "easeInOut" }}
        className="absolute right-0 top-1/3 h-[26rem] w-[26rem] rounded-full bg-teal-400/12 blur-3xl dark:bg-emerald-500/8"
      />
    </div>
  );
}

export function EditorialReveal({
  children,
  delay = 0,
  className = "",
}: {
  children: ReactNode;
  delay?: number;
  className?: string;
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 22 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.12 }}
      transition={{ duration: 0.65, delay, ease: EDITORIAL_EASE }}
      className={className}
    >
      {children}
    </motion.div>
  );
}

export function HairlineRule({ className = "" }: { className?: string }) {
  return (
    <motion.div
      initial={{ scaleX: 0 }}
      whileInView={{ scaleX: 1 }}
      viewport={{ once: true, amount: 0.3 }}
      transition={{ duration: 0.7, ease: EDITORIAL_EASE }}
      className={`h-px w-full origin-left bg-[var(--border-subtle)] ${className}`}
    />
  );
}

export function EditorialMarquee({ items }: { items: string[] }) {
  const repeated = [...items, ...items];
  return (
    <div className="relative overflow-hidden border-y border-[var(--border-subtle)] bg-[var(--bg-surface)]/75 py-4 backdrop-blur-sm">
      <div className="marquee-track">
        {repeated.map((item, idx) => (
          <div key={`${item}-${idx}`} className="flex items-center">
            <span className="font-display whitespace-nowrap px-5 text-xl font-bold uppercase tracking-tight text-[var(--text-primary)] sm:text-2xl">
              {item}
            </span>
            <span
              aria-hidden="true"
              className="font-mono-id text-lg font-bold text-[var(--volt-text)]"
            >
              ✳
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function ToolkitRow({
  index,
  title,
  subtitle,
  badge,
  onClick,
}: {
  index: string;
  title: string;
  subtitle?: string;
  badge: string;
  onClick?: () => void;
}) {
  return (
    <motion.button
      type="button"
      onClick={onClick}
      whileHover="hovered"
      className="group flex w-full items-center justify-between gap-4 border-b border-[var(--border-subtle)] py-4 text-left transition-colors hover:border-[var(--border-strong)]"
    >
      <div className="flex min-w-0 items-baseline gap-4">
        <span className="font-mono-id shrink-0 text-xs text-[var(--text-muted)] transition-colors group-hover:text-[var(--volt-text)]">
          {index}
        </span>
        <div className="min-w-0">
          <motion.div
            variants={{ hovered: { x: 8 } }}
            transition={{ duration: 0.28, ease: EDITORIAL_EASE }}
            className="font-display truncate text-base font-bold uppercase tracking-tight text-[var(--text-primary)] sm:text-lg"
          >
            {title}
          </motion.div>
          {subtitle && (
            <div className="mt-0.5 truncate font-mono-id text-[11px] text-[var(--text-muted)]">
              {subtitle}
            </div>
          )}
        </div>
      </div>
      <span className="font-mono-id shrink-0 border border-[var(--border-subtle)] px-2.5 py-1 text-[10px] font-semibold uppercase tracking-widest text-[var(--text-secondary)] transition-colors group-hover:border-[var(--volt-text)] group-hover:bg-[var(--volt)] group-hover:text-[var(--volt-ink)]">
        {badge}
      </span>
    </motion.button>
  );
}

export function HeartbeatMonitor() {
  return (
    <div className="inline-flex items-center gap-2 border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-1 font-mono-id text-[10px] font-medium uppercase tracking-wider text-[var(--text-secondary)]">
      <span className="relative flex h-2 w-2">
        <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-75" />
        <span className="relative inline-flex h-2 w-2 rounded-full bg-[var(--volt)]" />
      </span>
      <svg viewBox="0 0 64 18" className="h-3.5 w-10 text-[var(--volt-text)]" fill="none">
        <motion.path
          d="M 0 9 L 14 9 L 19 3 L 24 15 L 29 2 L 34 14 L 38 9 L 64 9"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          initial={{ pathLength: 0, opacity: 0.4 }}
          animate={{ pathLength: 1, opacity: [0.5, 1, 0.5] }}
          transition={{ duration: 2.2, repeat: Infinity, ease: "easeInOut" }}
        />
      </svg>
      <span className="hidden sm:inline">Live Sync</span>
    </div>
  );
}

export function VoiceOrbVisualizer({
  isConnected,
  isSpeaking,
  micLevel,
}: {
  isConnected: boolean;
  isSpeaking: boolean;
  micLevel: number;
}) {
  const weights = [0.4, 0.72, 1.0, 0.85, 0.6, 0.92, 0.75, 0.45];

  return (
    <div className="relative flex h-44 w-44 items-center justify-center">
      {/* Outer rotating dashed telemetry ring */}
      <motion.div
        aria-hidden="true"
        animate={{ rotate: 360 }}
        transition={{ duration: isConnected ? 10 : 26, repeat: Infinity, ease: "linear" }}
        className={`absolute inset-1 rounded-full border border-dashed ${
          isSpeaking
            ? "border-[var(--volt)]"
            : isConnected
            ? "border-emerald-400/70"
            : "border-[var(--border-strong)]"
        }`}
      />

      {/* Counter-rotating inner orbital ring */}
      <motion.div
        aria-hidden="true"
        animate={{ rotate: -360 }}
        transition={{ duration: isConnected ? 14 : 34, repeat: Infinity, ease: "linear" }}
        className="absolute inset-5 rounded-full border border-[var(--border-subtle)]"
      >
        <span className="absolute -top-1 left-1/2 h-2 w-2 -translate-x-1/2 rounded-full bg-[var(--volt)] shadow-[0_0_10px_var(--volt)]" />
      </motion.div>

      {/* Breathing glow core */}
      <motion.div
        aria-hidden="true"
        animate={{
          scale: isConnected ? [1, 1.12, 1] : [0.96, 1.04, 0.96],
          opacity: isConnected ? [0.35, 0.6, 0.35] : [0.16, 0.3, 0.16],
        }}
        transition={{ duration: isConnected ? 1.8 : 3.2, repeat: Infinity, ease: "easeInOut" }}
        className={`absolute inset-7 rounded-full blur-md ${
          isSpeaking
            ? "bg-[var(--volt)]/40"
            : isConnected
            ? "bg-emerald-500/35"
            : "bg-[var(--volt)]/20"
        }`}
      />

      {/* Expanding sonar pulse rings when live */}
      {isConnected && (
        <>
          <motion.span
            aria-hidden="true"
            animate={{ scale: [0.85, 1.35], opacity: [0.55, 0] }}
            transition={{ duration: 2, repeat: Infinity, ease: "easeOut" }}
            className={`absolute inset-4 rounded-full border-2 ${
              isSpeaking ? "border-[var(--volt)]" : "border-emerald-400"
            }`}
          />
          <motion.span
            aria-hidden="true"
            animate={{ scale: [0.85, 1.35], opacity: [0.45, 0] }}
            transition={{ duration: 2, delay: 0.9, repeat: Infinity, ease: "easeOut" }}
            className="absolute inset-4 rounded-full border border-[var(--volt)]/60"
          />
        </>
      )}

      {/* Center acoustic sphere with animated waveform bars */}
      <div className="relative z-10 flex h-24 w-24 items-center justify-center rounded-full border border-[var(--border-strong)] bg-[var(--bg-surface)]/95 shadow-lg backdrop-blur-md">
        <div className="flex h-12 items-center gap-1">
          {weights.map((weight, idx) => (
            <motion.div
              key={idx}
              animate={
                isConnected
                  ? { scaleY: isSpeaking ? 0.45 + 0.55 * weight : Math.max(0.22, micLevel * weight * 1.45) }
                  : { scaleY: [0.22, 0.35 + weight * 0.45, 0.22] }
              }
              transition={
                isConnected
                  ? { duration: 0.12 }
                  : { duration: 1.8, delay: idx * 0.12, repeat: Infinity, ease: "easeInOut" }
              }
              className={`h-10 w-1.5 origin-center rounded-full ${
                isSpeaking
                  ? "bg-[var(--volt)]"
                  : isConnected
                  ? "bg-emerald-500"
                  : "bg-gradient-to-t from-[var(--accent)] to-[var(--volt)]"
              }`}
            />
          ))}
        </div>
      </div>
    </div>
  );
}

const HOSPITAL_AGENTS = [
  { id: "supervisor_agent", label: "Supervisor Router" },
  { id: "doctor_agent", label: "Doctor Search" },
  { id: "availability_agent", label: "Slot Availability" },
  { id: "appointment_agent", label: "Appointment Manager" },
  { id: "patient_agent", label: "Patient Privacy" },
  { id: "hospital_info_agent", label: "Knowledge & FAQ" },
  { id: "analytics_agent", label: "Analytics Engine" },
];

export function AgentTopologyPanel({ activeSteps }: { activeSteps: AgentStep[] }) {
  const activeMap = new Map<string, AgentStep>();
  for (const s of activeSteps) activeMap.set(s.agent, s);

  return (
    <div className="space-y-1.5">
      {HOSPITAL_AGENTS.map((ag, idx) => {
        const step = activeMap.get(ag.id);
        const isActive = Boolean(step);
        return (
          <motion.div
            key={ag.id}
            initial={{ opacity: 0, x: 8 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ delay: idx * 0.035, ease: EDITORIAL_EASE }}
            className={`flex items-center justify-between border px-3 py-2 text-xs transition ${
              isActive
                ? "border-[var(--volt-text)] bg-[var(--accent-soft)]"
                : "border-[var(--border-subtle)] bg-[var(--bg-elevated)]/65"
            }`}
          >
            <div className="flex items-center gap-2">
              <span className="relative flex h-2 w-2">
                {isActive && (
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[var(--volt)] opacity-80" />
                )}
                <span
                  className={`relative inline-flex h-2 w-2 rounded-full ${
                    isActive ? "bg-[var(--volt)]" : "bg-[var(--text-muted)]/40"
                  }`}
                />
              </span>
              <div>
                <div className="font-medium text-[var(--text-primary)]">{ag.label}</div>
                {step && (
                  <div className="font-mono-id text-[10px] text-[var(--volt-text)]">{step.action}</div>
                )}
              </div>
            </div>
            <span className="font-mono-id text-[10px] uppercase text-[var(--text-muted)]">
              {step ? step.status : "standby"}
            </span>
          </motion.div>
        );
      })}
    </div>
  );
}

export const staggerContainer = {
  hidden: { opacity: 0 },
  show: {
    opacity: 1,
    transition: { staggerChildren: 0.055 },
  },
};

export const staggerItem = {
  hidden: { opacity: 0, y: 16 },
  show: {
    opacity: 1,
    y: 0,
    transition: { duration: 0.55, ease: EDITORIAL_EASE },
  },
};

export function KineticCard({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <motion.div
      layout
      variants={staggerItem}
      whileHover={{ y: -3, transition: { duration: 0.25, ease: EDITORIAL_EASE } }}
      className={`surface-card transition-colors duration-200 hover:border-[var(--border-strong)] ${className}`}
    >
      {children}
    </motion.div>
  );
}

export function EditorialPageHeader({
  kicker,
  title,
  meta,
}: {
  kicker: string;
  title: string;
  meta?: string;
}) {
  return (
    <div className="flex flex-col justify-between gap-3 border-b border-[var(--border-subtle)] pb-5 sm:flex-row sm:items-end">
      <div>
        <div className="font-mono-id text-[11px] uppercase tracking-[0.2em] text-[var(--volt-text)]">
          {kicker}
        </div>
        <h1 className="font-display mt-2 text-3xl font-bold uppercase tracking-tight sm:text-4xl">
          {title}
        </h1>
      </div>
      {meta && (
        <div className="font-mono-id text-xs uppercase tracking-wider text-[var(--text-muted)]">
          {meta}
        </div>
      )}
    </div>
  );
}

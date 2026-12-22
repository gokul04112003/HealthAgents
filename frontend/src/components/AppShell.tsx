import { useState, type ReactNode } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import {
  ArrowUpRight,
  AudioLines,
  BarChart3,
  Bot,
  Building2,
  CalendarClock,
  Database,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  Settings,
  ShieldCheck,
  Stethoscope,
  Sun,
  Users,
  X,
} from "lucide-react";
import { AnimatePresence, MotionConfig, motion } from "framer-motion";
import { useAuth } from "../hooks/useAuth";
import { useTheme } from "../hooks/useTheme";
import { AuthModal } from "./AuthModal";
import {
  AmbientBackdrop,
  EDITORIAL_EASE,
  HeartbeatMonitor,
  ScrollProgressLine,
  SmoothScrollController,
} from "./MotionPrimitives";

const NAV_ITEMS = [
  { to: "/", label: "Overview", icon: LayoutDashboard },
  { to: "/assistant", label: "AI Chat", icon: Bot, badge: "Live" },
  { to: "/voice", label: "Voice", icon: AudioLines, badge: "PCM" },
  { to: "/doctors", label: "Doctors", icon: Stethoscope },
  { to: "/appointments", label: "Bookings", icon: CalendarClock },
  { to: "/patients", label: "Patients", icon: Users },
  { to: "/departments", label: "Depts", icon: Building2 },
  { to: "/analytics", label: "Analytics", icon: BarChart3 },
  { to: "/database", label: "Database", icon: Database },
];

export function AppShell({ children }: { children: ReactNode }) {
  const { session, openAuthModal, logout } = useAuth();
  const { resolvedTheme, toggleQuickTheme } = useTheme();
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();

  return (
    <MotionConfig reducedMotion="user">
      <div className="relative min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
        <SmoothScrollController />
        <ScrollProgressLine />
        <AmbientBackdrop />

        {/* Architectural Sticky Header */}
        <header className="sticky top-0 z-30 border-b border-[var(--border-subtle)] bg-[var(--bg-canvas)]/88 backdrop-blur-md">
          <div className="mx-auto flex h-16 max-w-[1400px] items-center justify-between gap-4 px-4 sm:px-8">
            {/* Brand Monogram */}
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setMobileOpen(true)}
                aria-label="Open navigation menu"
                className="border border-[var(--border-subtle)] p-2 text-[var(--text-secondary)] hover:border-[var(--border-strong)] lg:hidden"
              >
                <Menu className="h-4 w-4" />
              </button>
              <Link to="/" className="group flex items-center gap-2.5">
                <span className="font-display text-lg font-bold tracking-tighter text-[var(--text-primary)]">
                  MF<span className="text-[var(--volt-text)]">.</span>AI
                </span>
                <span className="hidden border-l border-[var(--border-subtle)] pl-2.5 font-mono-id text-[10px] uppercase tracking-[0.18em] text-[var(--text-muted)] sm:inline">
                  Hospital OS
                </span>
              </Link>
            </div>

            {/* Center Horizontal Editorial Nav */}
            <nav aria-label="Main navigation" className="hidden items-center gap-4 lg:flex xl:gap-6">
              {NAV_ITEMS.map((item) => {
                const active =
                  item.to === "/" ? location.pathname === "/" : location.pathname.startsWith(item.to);
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.to === "/"}
                    className={`relative py-1 font-mono-id text-[11px] font-medium uppercase tracking-[0.14em] transition-colors ${
                      active
                        ? "text-[var(--text-primary)]"
                        : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                    }`}
                  >
                    <span className="flex items-center gap-1.5">
                      {item.label}
                      {item.badge && (
                        <span className="h-1.5 w-1.5 rounded-full bg-[var(--volt)]" />
                      )}
                    </span>
                    {active && (
                      <motion.span
                        layoutId="activeTopNavRule"
                        transition={{ duration: 0.35, ease: EDITORIAL_EASE }}
                        className="absolute inset-x-0 -bottom-[21px] h-[2px] bg-[var(--volt)]"
                      />
                    )}
                  </NavLink>
                );
              })}
            </nav>

            {/* Right Telemetry & Volt CTA */}
            <div className="flex items-center gap-2">
              <div className="hidden xl:block">
                <HeartbeatMonitor />
              </div>

              <NavLink
                to="/settings"
                aria-label="Settings"
                title="Settings"
                className={({ isActive }) =>
                  `flex h-9 w-9 items-center justify-center border transition ${
                    isActive
                      ? "border-[var(--volt-text)] bg-[var(--accent-soft)] text-[var(--volt-text)]"
                      : "border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:border-[var(--border-strong)] hover:text-[var(--text-primary)]"
                  }`
                }
              >
                <Settings className="h-4 w-4" />
              </NavLink>

              <button
                type="button"
                onClick={toggleQuickTheme}
                aria-label={
                  resolvedTheme === "dark" ? "Switch to light theme" : "Switch to dark theme"
                }
                title={
                  resolvedTheme === "dark" ? "Switch to light theme" : "Switch to dark theme"
                }
                className="flex h-9 w-9 items-center justify-center border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-secondary)] transition hover:border-[var(--border-strong)] hover:text-[var(--text-primary)]"
              >
                {resolvedTheme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
              </button>

              <button
                type="button"
                onClick={openAuthModal}
                className="hidden items-center gap-1.5 border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 font-mono-id text-[11px] font-medium uppercase tracking-wider text-[var(--text-primary)] transition hover:border-[var(--border-strong)] sm:inline-flex"
              >
                <ShieldCheck className="h-3.5 w-3.5 text-[var(--volt-text)]" />
                {session
                  ? session.role === "staff"
                    ? session.staff_id ?? "STAFF"
                    : session.role === "doctor"
                    ? `${session.doctor_id ?? "DOCTOR"}`
                    : session.patient_id
                  : "SIGN IN"}
              </button>

              <Link
                to="/assistant"
                className="volt-btn group inline-flex items-center gap-1.5 px-3.5 py-2 font-mono-id text-[11px] font-bold uppercase tracking-[0.12em]"
              >
                <span>LET&apos;S TALK</span>
                <ArrowUpRight className="h-3.5 w-3.5 transition-transform duration-200 group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />
              </Link>
            </div>
          </div>
        </header>

        {/* Responsive Mobile Drawer */}
        <AnimatePresence>
          {mobileOpen && (
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="fixed inset-0 z-50 flex lg:hidden"
            >
              <div
                className="fixed inset-0 bg-black/65 backdrop-blur-xs"
                onClick={() => setMobileOpen(false)}
              />
              <motion.aside
                initial={{ x: -290 }}
                animate={{ x: 0 }}
                exit={{ x: -290 }}
                transition={{ duration: 0.35, ease: EDITORIAL_EASE }}
                className="relative z-10 flex w-72 flex-col justify-between border-r border-[var(--border-strong)] bg-[var(--bg-canvas)] p-5"
              >
                <div>
                  <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-4">
                    <span className="font-display text-lg font-bold tracking-tight">
                      MF<span className="text-[var(--volt-text)]">.</span>AI
                    </span>
                    <button
                      type="button"
                      onClick={() => setMobileOpen(false)}
                      aria-label="Close navigation menu"
                      className="border border-[var(--border-subtle)] p-1.5 text-[var(--text-muted)]"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </div>
                  <nav aria-label="Mobile navigation" className="mt-5 space-y-1">
                    {[...NAV_ITEMS, { to: "/settings", label: "Settings", icon: Settings }].map(
                      (item) => {
                        const Icon = item.icon;
                        const active =
                          item.to === "/"
                            ? location.pathname === "/"
                            : location.pathname.startsWith(item.to);
                        return (
                          <NavLink
                            key={item.to}
                            to={item.to}
                            end={item.to === "/"}
                            onClick={() => setMobileOpen(false)}
                            className={`flex items-center justify-between border px-3 py-2.5 font-mono-id text-xs uppercase tracking-wider transition ${
                              active
                                ? "border-[var(--volt-text)] bg-[var(--volt)] font-bold text-[var(--volt-ink)]"
                                : "border-transparent text-[var(--text-secondary)] hover:border-[var(--border-subtle)]"
                            }`}
                          >
                            <span className="flex items-center gap-2.5">
                              <Icon className="h-4 w-4" />
                              {item.label}
                            </span>
                            <ArrowUpRight className="h-3.5 w-3.5 opacity-60" />
                          </NavLink>
                        );
                      }
                    )}
                  </nav>
                </div>

                <div className="border-t border-[var(--border-subtle)] pt-4">
                  {session ? (
                    <div className="space-y-2">
                      <div className="font-mono-id text-xs font-semibold">
                        {session.role === "staff"
                          ? session.staff_id
                            ? `${session.staff_name ?? "HOSPITAL STAFF"} (${session.staff_id})`
                            : "HOSPITAL STAFF"
                          : session.role === "doctor"
                          ? `${session.doctor_name ?? "DOCTOR"} (${session.doctor_id})`
                          : `${session.patient_name ?? "PATIENT"} (${session.patient_id})`}
                      </div>
                      <button
                        type="button"
                        onClick={logout}
                        className="inline-flex items-center gap-1.5 font-mono-id text-xs uppercase text-rose-500 hover:underline"
                      >
                        <LogOut className="h-3.5 w-3.5" /> Sign Out
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => {
                        setMobileOpen(false);
                        openAuthModal();
                      }}
                      className="volt-btn w-full py-2.5 font-mono-id text-xs font-bold uppercase tracking-wider"
                    >
                      Verify Patient / Staff
                    </button>
                  )}
                </div>
              </motion.aside>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Main Viewport */}
        <main className="relative z-10 mx-auto max-w-[1400px] px-4 py-8 sm:px-8 sm:py-10">
          <AnimatePresence mode="wait">
            <motion.div
              key={location.pathname}
              initial={{ opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.35, ease: EDITORIAL_EASE }}
            >
              {children}
            </motion.div>
          </AnimatePresence>
        </main>

        <AuthModal />
      </div>
    </MotionConfig>
  );
}

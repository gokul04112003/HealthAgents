import { useEffect, useState } from "react";
import { Cpu, Monitor, Moon, ShieldCheck, Sun } from "lucide-react";
import { EditorialPageHeader } from "../components/MotionPrimitives";
import { useAuth } from "../hooks/useAuth";
import { useTheme, type ColorSchemePreference } from "../hooks/useTheme";
import { hospitalApi } from "../services/api";
import type { HealthStatus } from "../types/hospital";

export function SettingsPage() {
  const { preference, resolvedTheme, setPreference } = useTheme();
  const { session, openAuthModal, logout } = useAuth();
  const [health, setHealth] = useState<HealthStatus | null>(null);

  useEffect(() => {
    hospitalApi.getHealth().then(setHealth).catch(() => {});
  }, []);

  const themeOptions: { value: ColorSchemePreference; label: string; icon: typeof Sun }[] = [
    { value: "system", label: `System (Currently ${resolvedTheme})`, icon: Monitor },
    { value: "light", label: "Light", icon: Sun },
    { value: "dark", label: "Dark", icon: Moon },
  ];

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <EditorialPageHeader
        kicker="/ 08 — PREFERENCES & RUNTIME"
        title="System Settings"
        meta={`THEME: ${resolvedTheme.toUpperCase()}`}
      />
      {/* Appearance */}
      <section className="surface-card rounded-2xl p-6">
        <h2 className="font-display text-base font-semibold">Appearance &amp; Theme</h2>
        <p className="mt-1 text-xs text-[var(--text-muted)]">
          Follows your operating system color scheme by default, or pin Light / Dark mode.
        </p>

        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
          {themeOptions.map((opt) => {
            const Icon = opt.icon;
            const active = preference === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                onClick={() => setPreference(opt.value)}
                className={`flex items-center gap-2.5 rounded-xl border px-4 py-3 text-xs font-medium transition ${
                  active
                    ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent-text)]"
                    : "border-[var(--border-subtle)] bg-[var(--bg-elevated)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                <Icon className="h-4 w-4" />
                <span>{opt.label}</span>
              </button>
            );
          })}
        </div>
      </section>

      {/* Active Session */}
      <section className="surface-card rounded-2xl p-6">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="font-display text-base font-semibold">Identity &amp; Session</h2>
            <p className="mt-1 text-xs text-[var(--text-muted)]">
              Manage verified patient credentials or staff portal access.
            </p>
          </div>
          <ShieldCheck className="h-5 w-5 text-[var(--accent)]" />
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-[var(--bg-elevated)] p-4 text-sm">
          <div>
            <div className="font-semibold">
              {session
                ? session.role === "staff"
                  ? session.staff_id
                    ? `Authenticated Staff: ${session.staff_name} (${session.staff_id})`
                    : "Authenticated as Hospital Staff"
                  : session.role === "doctor"
                  ? `Signed In Doctor: ${session.doctor_name} (${session.doctor_id})`
                  : `Verified Patient: ${session.patient_name} (${session.patient_id})`
                : "Not signed in (Public Read-Only Mode)"}
            </div>
            {session && (
              <div className="mt-0.5 text-xs text-[var(--text-muted)]">
                Token expires {new Date(session.expires_at * 1000).toLocaleTimeString()}
              </div>
            )}
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={openAuthModal}
              className="rounded-xl bg-[var(--accent)] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[var(--accent-hover)]"
            >
              {session ? "Switch Account" : "Verify / Sign In"}
            </button>
            {session && (
              <button
                type="button"
                onClick={logout}
                className="rounded-xl border border-[var(--border-subtle)] px-3.5 py-2 text-xs font-medium text-rose-600 dark:text-rose-400"
              >
                Sign Out
              </button>
            )}
          </div>
        </div>
      </section>

      {/* AI Model Configuration Status */}
      <section className="surface-card rounded-2xl p-6">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="font-display text-base font-semibold">
              AI Model &amp; Backend Configuration
            </h2>
            <p className="mt-1 text-xs text-[var(--text-muted)]">
              Live status reported by <code className="font-mono-id">/api/health</code> (API keys remain server-side only).
            </p>
          </div>
          <Cpu className="h-5 w-5 text-[var(--accent)]" />
        </div>

        {health ? (
          <dl className="mt-4 grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
            <div className="rounded-xl bg-[var(--bg-elevated)] p-3.5">
              <dt className="text-[var(--text-muted)]">Primary LLM (Gemini)</dt>
              <dd className="mt-1 font-semibold">
                {health.ai_models.primary_model}{" "}
                <span
                  className={
                    health.ai_models.primary_configured
                      ? "text-emerald-600 dark:text-emerald-400"
                      : "text-amber-600"
                  }
                >
                  ({health.ai_models.primary_configured ? "Configured" : "Not configured"})
                </span>
              </dd>
            </div>
            <div className="rounded-xl bg-[var(--bg-elevated)] p-3.5">
              <dt className="text-[var(--text-muted)]">Fallback LLM (OpenRouter)</dt>
              <dd className="mt-1 font-semibold">
                {health.ai_models.fallback_model}{" "}
                <span
                  className={
                    health.ai_models.fallback_configured
                      ? "text-emerald-600 dark:text-emerald-400"
                      : "text-amber-600"
                  }
                >
                  ({health.ai_models.fallback_configured ? "Configured" : "Not configured"})
                </span>
              </dd>
            </div>
            <div className="rounded-xl bg-[var(--bg-elevated)] p-3.5">
              <dt className="text-[var(--text-muted)]">SQLite Database</dt>
              <dd className="mt-1 font-semibold">
                {health.database_connected ? "Connected (hospital.db)" : "Disconnected"}
              </dd>
            </div>
            <div className="rounded-xl bg-[var(--bg-elevated)] p-3.5">
              <dt className="text-[var(--text-muted)]">Hospital Timezone</dt>
              <dd className="mt-1 font-semibold">{health.hospital_timezone}</dd>
            </div>
            {health.whatsapp && (
              <div className="rounded-xl bg-[var(--bg-elevated)] p-3.5 sm:col-span-2">
                <dt className="text-[var(--text-muted)]">Meta WhatsApp Business Cloud API</dt>
                <dd className="mt-1 flex flex-wrap items-center gap-2 font-semibold">
                  <span
                    className={
                      health.whatsapp.enabled && health.whatsapp.access_token_configured
                        ? "text-emerald-600 dark:text-emerald-400"
                        : "text-amber-500"
                    }
                  >
                    {health.whatsapp.enabled ? "Enabled" : "Disabled"} ({health.whatsapp.api_version})
                  </span>
                  <span className="text-[var(--text-muted)]">·</span>
                  <span>
                    Phone ID: {health.whatsapp.phone_number_id_configured ? "Configured" : "Missing"}
                  </span>
                  <span className="text-[var(--text-muted)]">·</span>
                  <span>
                    WABA ID: {health.whatsapp.business_account_id_configured ? "Configured" : "Missing"}
                  </span>
                  <span className="text-[var(--text-muted)]">·</span>
                  <span>
                    Token: {health.whatsapp.access_token_configured ? "Configured" : "Missing"}
                  </span>
                </dd>
              </div>
            )}
          </dl>
        ) : (
          <div className="mt-4 text-xs text-[var(--text-muted)]">Backend telemetry unavailable.</div>
        )}
      </section>
    </div>
  );
}

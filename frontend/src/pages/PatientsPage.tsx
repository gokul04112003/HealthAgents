import { useEffect, useState } from "react";
import { CalendarClock, Search, ShieldCheck, User } from "lucide-react";
import { EditorialPageHeader } from "../components/MotionPrimitives";
import { useAuth } from "../hooks/useAuth";
import { hospitalApi } from "../services/api";
import type { Appointment, Patient } from "../types/hospital";

export function PatientsPage() {
  const { session, openAuthModal } = useAuth();
  const [patients, setPatients] = useState<Patient[]>([]);
  const [query, setQuery] = useState("");
  const [selectedPatient, setSelectedPatient] = useState<Patient | null>(null);
  const [history, setHistory] = useState<Appointment[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!session) return;
    let active = true;
    setLoading(true);
    setError(null);

    async function load() {
      try {
        if (session?.role === "staff") {
          const list = await hospitalApi.getPatients(query || undefined);
          if (!active) return;
          setPatients(list);
          if (list.length > 0 && !selectedPatient) {
            setSelectedPatient(list[0]);
            const appts = await hospitalApi.getPatientAppointments(list[0].patient_id);
            if (active) setHistory(appts);
          }
        } else if (session?.patient_id) {
          const [prof, appts] = await Promise.all([
            hospitalApi.getPatientProfile(session.patient_id),
            hospitalApi.getPatientAppointments(session.patient_id),
          ]);
          if (!active) return;
          setPatients([prof]);
          setSelectedPatient(prof);
          setHistory(appts);
        }
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Failed to load patient data");
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session, query]);

  const selectPatient = async (p: Patient) => {
    setSelectedPatient(p);
    const appts = await hospitalApi.getPatientAppointments(p.patient_id).catch(() => []);
    setHistory(appts);
  };

  if (!session) {
    return (
      <div className="surface-card mx-auto max-w-lg rounded-2xl p-8 text-center">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--accent-soft)] text-[var(--accent-text)]">
          <ShieldCheck className="h-6 w-6" />
        </div>
        <h2 className="font-display mt-4 text-lg font-semibold">
          Protected Patient Records
        </h2>
        <p className="mt-2 text-sm text-[var(--text-secondary)]">
          Verify your Patient ID to view your own profile and appointment history, or sign in as Hospital Staff to search the patient directory.
        </p>
        <button
          type="button"
          onClick={openAuthModal}
          className="mt-5 rounded-xl bg-[var(--accent)] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[var(--accent-hover)]"
        >
          Verify Patient / Staff Sign In
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <EditorialPageHeader
        kicker="/ 05 — PROTECTED PROFILES"
        title="Patient Directory"
        meta={`${patients.length} AUTHORIZED PROFILE${patients.length === 1 ? "" : "S"}`}
      />
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
      {/* Directory List */}
      <div className="surface-card space-y-4 rounded-2xl p-4">
        <div className="flex items-center justify-between">
          <h2 className="font-display text-base font-semibold">
            {session.role === "staff" ? "Patient Directory" : "Verified Profile"}
          </h2>
          <span className="text-xs text-[var(--text-muted)]">{patients.length} record(s)</span>
        </div>

        {session.role === "staff" && (
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search ID, name, phone..."
              className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] py-2 pl-9 pr-3 text-sm outline-none focus:border-[var(--accent)]"
            />
          </div>
        )}

        {error && (
          <div className="rounded-lg bg-rose-500/10 p-3 text-xs text-rose-600 dark:text-rose-400">
            {error}
          </div>
        )}

        <div className="space-y-2">
          {loading ? (
            <div className="h-24 animate-pulse rounded-xl bg-[var(--bg-elevated)]" />
          ) : (
            patients.map((p) => (
              <button
                key={p.patient_id}
                type="button"
                onClick={() => void selectPatient(p)}
                className={`flex w-full items-center justify-between rounded-xl border p-3 text-left text-xs transition ${
                  selectedPatient?.patient_id === p.patient_id
                    ? "border-[var(--accent)] bg-[var(--accent-soft)]"
                    : "border-[var(--border-subtle)] bg-[var(--bg-elevated)] hover:border-[var(--border-strong)]"
                }`}
              >
                <div>
                  <div className="font-semibold text-[var(--text-primary)]">{p.patient_name}</div>
                  <div className="text-[var(--text-muted)]">
                    {p.gender ?? "—"} · Age {p.age ?? "—"}
                  </div>
                </div>
                <span className="font-mono-id rounded bg-[var(--bg-surface)] px-2 py-0.5 text-[11px] font-semibold">
                  {p.patient_id}
                </span>
              </button>
            ))
          )}
        </div>
      </div>

      {/* Patient Profile & History */}
      <div className="surface-card rounded-2xl p-6 lg:col-span-2">
        {selectedPatient ? (
          <div className="space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--border-subtle)] pb-4">
              <div className="flex items-center gap-3">
                <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--accent-soft)] text-[var(--accent-text)]">
                  <User className="h-6 w-6" />
                </div>
                <div>
                  <h3 className="font-display text-lg font-bold">{selectedPatient.patient_name}</h3>
                  <div className="font-mono-id text-xs text-[var(--text-muted)]">
                    Patient ID: {selectedPatient.patient_id}
                  </div>
                </div>
              </div>
              <div className="text-right text-xs text-[var(--text-secondary)]">
                <div>{selectedPatient.phone ?? "—"}</div>
                <div>{selectedPatient.email ?? "—"}</div>
              </div>
            </div>

            <div>
              <h4 className="mb-3 flex items-center gap-2 text-sm font-semibold">
                <CalendarClock className="h-4 w-4 text-[var(--accent)]" />
                Appointment History ({history.length})
              </h4>
              {history.length === 0 ? (
                <div className="rounded-xl bg-[var(--bg-elevated)] p-4 text-xs text-[var(--text-muted)]">
                  No appointments found for this patient.
                </div>
              ) : (
                <div className="space-y-2.5">
                  {history.map((a) => (
                    <div
                      key={a.appointment_id}
                      className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3.5 text-xs"
                    >
                      <div>
                        <div className="font-semibold">
                          {a.doctor_name} · {a.department_name}
                        </div>
                        <div className="mt-0.5 text-[var(--text-muted)]">
                          {a.schedule_date} ({a.start_time} – {a.end_time}) · {a.reason}
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="font-mono-id text-[11px] text-[var(--text-muted)]">
                          {a.appointment_id}
                        </span>
                        <span
                          className={`rounded px-2 py-0.5 font-semibold ${
                            a.appointment_status === "Booked"
                              ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
                              : "bg-rose-500/15 text-rose-600 dark:text-rose-400"
                          }`}
                        >
                          {a.appointment_status}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        ) : (
          <div className="py-12 text-center text-sm text-[var(--text-muted)]">
            Select a patient to inspect their profile and appointment history.
          </div>
        )}
      </div>
      </div>
    </div>
  );
}

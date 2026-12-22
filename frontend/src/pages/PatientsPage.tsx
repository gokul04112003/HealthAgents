import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import {
  Ban,
  CalendarClock,
  CheckCircle2,
  Database,
  Edit3,
  MessageSquare,
  Plus,
  Search,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  User,
  X,
} from "lucide-react";
import { EditorialPageHeader } from "../components/MotionPrimitives";
import { useAuth } from "../hooks/useAuth";
import { hospitalApi } from "../services/api";
import type { Appointment, Patient, ScopedWhatsAppNotification } from "../types/hospital";

export function PatientsPage() {
  const { session, openAuthModal } = useAuth();
  const [patients, setPatients] = useState<Patient[]>([]);
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<"" | "Active" | "Blocked" | "Deleted">("");
  const [selectedPatient, setSelectedPatient] = useState<Patient | null>(null);
  const [history, setHistory] = useState<Appointment[]>([]);
  const [myNotifications, setMyNotifications] = useState<ScopedWhatsAppNotification[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Add/Edit Modal
  const formDialogRef = useRef<HTMLDialogElement>(null);
  const [editingPatient, setEditingPatient] = useState<Patient | null>(null);
  const [formName, setFormName] = useState("");
  const [formAge, setFormAge] = useState("");
  const [formGender, setFormGender] = useState("Male");
  const [formPhone, setFormPhone] = useState("");
  const [formEmail, setFormEmail] = useState("");
  const [formWhatsapp, setFormWhatsapp] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Block Modal
  const blockDialogRef = useRef<HTMLDialogElement>(null);
  const [blockTarget, setBlockTarget] = useState<Patient | null>(null);
  const [blockReason, setBlockReason] = useState("");
  const [blockError, setBlockError] = useState<string | null>(null);

  // Delete Confirmation Modal
  const deleteDialogRef = useRef<HTMLDialogElement>(null);
  const [deleteTarget, setDeleteTarget] = useState<Patient | null>(null);

  const loadPatients = async (preferId?: string) => {
    if (!session) return;
    setLoading(true);
    setError(null);
    try {
      if (session.role === "staff") {
        const list = await hospitalApi.getPatients(
          query || undefined,
          statusFilter || undefined
        );
        setPatients(list);
        const targetId = preferId ?? selectedPatient?.patient_id;
        const match =
          (targetId ? list.find((p) => p.patient_id === targetId) : undefined) ?? list[0] ?? null;
        setSelectedPatient(match);
        if (match) {
          const appts = await hospitalApi.getPatientAppointments(match.patient_id).catch(() => []);
          setHistory(appts);
        } else {
          setHistory([]);
        }
      } else if (session.patient_id) {
        const [prof, appts, notifs] = await Promise.all([
          hospitalApi.getPatientProfile(session.patient_id),
          hospitalApi.getPatientAppointments(session.patient_id),
          hospitalApi.getMyWhatsAppNotifications().catch(() => []),
        ]);
        setPatients([prof]);
        setSelectedPatient(prof);
        setHistory(appts);
        setMyNotifications(notifs);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load patient data");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadPatients();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session, query, statusFilter]);

  const selectPatient = async (p: Patient) => {
    setSelectedPatient(p);
    const appts = await hospitalApi.getPatientAppointments(p.patient_id).catch(() => []);
    setHistory(appts);
  };

  const openFormModal = (patient?: Patient) => {
    setEditingPatient(patient ?? null);
    setFormName(patient?.patient_name ?? "");
    setFormAge(patient?.age !== null && patient?.age !== undefined ? String(patient.age) : "");
    setFormGender(patient?.gender ?? "Male");
    setFormPhone(patient?.phone ?? "");
    setFormEmail(patient?.email ?? "");
    setFormWhatsapp(patient?.whatsapp_number ?? "");
    setFormError(null);
    formDialogRef.current?.showModal();
  };

  const closeFormModal = () => {
    if (formDialogRef.current) {
      formDialogRef.current.returnValue = "";
      formDialogRef.current.close();
    }
  };

  const handleFormSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setFormError(null);
    try {
      const payload = {
        patient_name: formName.trim(),
        age: formAge.trim() ? Number(formAge) : null,
        gender: formGender || null,
        phone: formPhone.trim() || null,
        email: formEmail.trim() || null,
        whatsapp_number: formWhatsapp.trim() || null,
      };
      if (editingPatient) {
        const res = await hospitalApi.updatePatient(editingPatient.patient_id, payload);
        setNotice(res.message ?? `Updated ${editingPatient.patient_id}.`);
        closeFormModal();
        await loadPatients(editingPatient.patient_id);
      } else {
        const res = await hospitalApi.createPatient(payload);
        setNotice(res.message ?? `Created ${res.data.patient_id}.`);
        closeFormModal();
        await loadPatients(res.data.patient_id);
      }
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Failed to save patient");
    } finally {
      setSubmitting(false);
    }
  };

  const openBlockModal = (patient: Patient) => {
    setBlockTarget(patient);
    setBlockReason(patient.block_reason ?? "");
    setBlockError(null);
    blockDialogRef.current?.showModal();
  };

  const handleBlockSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!blockTarget) return;
    setSubmitting(true);
    setBlockError(null);
    try {
      const res = await hospitalApi.blockPatient(blockTarget.patient_id, blockReason.trim());
      setNotice(res.message ?? `Blocked ${blockTarget.patient_id}.`);
      blockDialogRef.current?.close();
      await loadPatients(blockTarget.patient_id);
    } catch (err) {
      setBlockError(err instanceof Error ? err.message : "Failed to block patient");
    } finally {
      setSubmitting(false);
    }
  };

  const handleUnblock = async (patient: Patient) => {
    setSubmitting(true);
    setError(null);
    try {
      const res = await hospitalApi.unblockPatient(patient.patient_id);
      setNotice(res.message ?? `Unblocked ${patient.patient_id}.`);
      await loadPatients(patient.patient_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to unblock patient");
    } finally {
      setSubmitting(false);
    }
  };

  const openDeleteModal = (patient: Patient) => {
    setDeleteTarget(patient);
    deleteDialogRef.current?.showModal();
  };

  const handleDeleteConfirm = async () => {
    if (!deleteTarget) return;
    setSubmitting(true);
    setError(null);
    try {
      const res = await hospitalApi.deletePatient(deleteTarget.patient_id);
      setNotice(res.message ?? `Deleted ${deleteTarget.patient_id}.`);
      deleteDialogRef.current?.close();
      await loadPatients();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete patient");
      deleteDialogRef.current?.close();
    } finally {
      setSubmitting(false);
    }
  };

  const statusBadge = (st?: string) => {
    const val = st || "Active";
    if (val === "Blocked") {
      return "border border-amber-500/40 bg-amber-500/15 text-amber-400";
    }
    if (val === "Deleted") {
      return "border border-rose-500/40 bg-rose-500/15 text-rose-400";
    }
    return "border border-emerald-500/40 bg-emerald-500/15 text-emerald-400";
  };

  if (!session) {
    return (
      <div className="surface-card mx-auto max-w-lg rounded-2xl p-8 text-center">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--accent-soft)] text-[var(--accent-text)]">
          <ShieldCheck className="h-6 w-6" />
        </div>
        <h2 className="font-display mt-4 text-lg font-semibold">Protected Patient Records</h2>
        <p className="mt-2 text-sm text-[var(--text-secondary)]">
          Verify your Patient ID to view your own profile and appointment history, or sign in as Hospital Staff to manage patients.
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
      <div className="flex flex-wrap items-end justify-between gap-4">
        <EditorialPageHeader
          kicker="/ 05 — PROTECTED PROFILES"
          title={session.role === "staff" ? "Patient Management" : "Patient Directory"}
          meta={`${patients.length} AUTHORIZED PROFILE${patients.length === 1 ? "" : "S"}`}
        />
        {session.role === "staff" && (
          <div className="flex flex-wrap items-center gap-2">
            <Link
              to="/database"
              className="inline-flex items-center gap-1.5 border border-[var(--border-subtle)] px-3.5 py-2 font-mono-id text-xs uppercase tracking-wider text-[var(--text-secondary)] hover:border-[var(--border-strong)] hover:text-[var(--text-primary)]"
            >
              <Database className="h-3.5 w-3.5" />
              Live Database
            </Link>
            <button
              type="button"
              onClick={() => openFormModal()}
              className="volt-btn inline-flex items-center gap-1.5 px-4 py-2 font-mono-id text-xs font-bold uppercase tracking-wider"
            >
              <Plus className="h-3.5 w-3.5" />
              Add Patient
            </button>
          </div>
        )}
      </div>

      {notice && (
        <div className="flex items-center justify-between border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 font-mono-id text-xs text-emerald-400">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice(null)} aria-label="Dismiss notice">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {error && (
        <div className="border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 font-mono-id text-xs text-rose-400">
          {error}
        </div>
      )}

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
            <div className="space-y-2.5">
              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]" />
                <input
                  type="search"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Search ID, name, phone, email..."
                  className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] py-2 pl-9 pr-3 text-sm outline-none focus:border-[var(--accent)]"
                />
              </div>
              <div className="grid grid-cols-4 gap-1 bg-[var(--bg-elevated)] p-1">
                {(["", "Active", "Blocked", "Deleted"] as const).map((st) => (
                  <button
                    key={st || "ALL"}
                    type="button"
                    onClick={() => setStatusFilter(st)}
                    className={`py-1 font-mono-id text-[10px] uppercase tracking-wider transition ${
                      statusFilter === st
                        ? "bg-[var(--volt)] font-bold text-[var(--volt-ink)]"
                        : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                    }`}
                  >
                    {st || "All"}
                  </button>
                ))}
              </div>
            </div>
          )}

          <div className="max-h-[560px] space-y-2 overflow-y-auto">
            {loading ? (
              <div className="h-24 animate-pulse rounded-xl bg-[var(--bg-elevated)]" />
            ) : patients.length === 0 ? (
              <div className="rounded-xl bg-[var(--bg-elevated)] p-4 text-center text-xs text-[var(--text-muted)]">
                No matching patients found.
              </div>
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
                  <div className="min-w-0 pr-2">
                    <div className="truncate font-semibold text-[var(--text-primary)]">
                      {p.patient_name}
                    </div>
                    <div className="mt-0.5 text-[var(--text-muted)]">
                      {p.gender ?? "—"} · Age {p.age ?? "—"} · {p.appointment_count ?? 0} appt(s)
                    </div>
                  </div>
                  <div className="flex shrink-0 flex-col items-end gap-1">
                    <span className="font-mono-id rounded bg-[var(--bg-surface)] px-2 py-0.5 text-[11px] font-semibold">
                      {p.patient_id}
                    </span>
                    <span
                      className={`px-1.5 py-0.5 font-mono-id text-[9px] uppercase ${statusBadge(p.status)}`}
                    >
                      {p.status ?? "Active"}
                    </span>
                  </div>
                </button>
              ))
            )}
          </div>
        </div>

        {/* Patient Profile & History */}
        <div className="surface-card rounded-2xl p-6 lg:col-span-2">
          {selectedPatient ? (
            <div className="space-y-6">
              <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[var(--border-subtle)] pb-4">
                <div className="flex items-center gap-3">
                  <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--accent-soft)] text-[var(--accent-text)]">
                    <User className="h-6 w-6" />
                  </div>
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="font-display text-lg font-bold">{selectedPatient.patient_name}</h3>
                      <span
                        className={`px-2 py-0.5 font-mono-id text-[10px] uppercase ${statusBadge(selectedPatient.status)}`}
                      >
                        {selectedPatient.status ?? "Active"}
                      </span>
                    </div>
                    <div className="font-mono-id text-xs text-[var(--text-muted)]">
                      ID: {selectedPatient.patient_id}
                      {selectedPatient.created_at ? ` · Registered ${selectedPatient.created_at}` : ""}
                    </div>
                  </div>
                </div>

                <div className="text-right text-xs text-[var(--text-secondary)]">
                  <div>Phone: {selectedPatient.phone ?? "—"}</div>
                  <div>Email: {selectedPatient.email ?? "—"}</div>
                  {selectedPatient.whatsapp_number && (
                    <div>WhatsApp: {selectedPatient.whatsapp_number}</div>
                  )}
                </div>
              </div>

              {selectedPatient.status === "Blocked" && (
                <div className="flex items-start gap-2.5 border border-amber-500/40 bg-amber-500/10 p-3.5 text-xs text-amber-300">
                  <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
                  <div>
                    <div className="font-mono-id font-bold uppercase">Booking Blocked</div>
                    <div className="mt-0.5">
                      Reason: {selectedPatient.block_reason || "Blocked by hospital staff."}
                    </div>
                  </div>
                </div>
              )}

              {selectedPatient.status === "Deleted" && (
                <div className="flex items-start gap-2.5 border border-rose-500/40 bg-rose-500/10 p-3.5 text-xs text-rose-300">
                  <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
                  <div>
                    <div className="font-mono-id font-bold uppercase">Deactivated / Soft-Deleted</div>
                    <div className="mt-0.5">
                      Preserved in database for appointment history ({selectedPatient.deleted_at ?? "—"}).
                    </div>
                  </div>
                </div>
              )}

              {session.role === "staff" && selectedPatient.status !== "Deleted" && (
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => openFormModal(selectedPatient)}
                    className="inline-flex items-center gap-1.5 border border-[var(--border-subtle)] px-3 py-1.5 font-mono-id text-xs uppercase tracking-wider text-[var(--text-primary)] hover:border-[var(--border-strong)]"
                  >
                    <Edit3 className="h-3.5 w-3.5" />
                    Edit Info
                  </button>

                  {selectedPatient.status === "Blocked" ? (
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => void handleUnblock(selectedPatient)}
                      className="inline-flex items-center gap-1.5 border border-emerald-500/50 bg-emerald-500/10 px-3 py-1.5 font-mono-id text-xs uppercase tracking-wider text-emerald-400 hover:bg-emerald-500/20 disabled:opacity-50"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Unblock Booking
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => openBlockModal(selectedPatient)}
                      className="inline-flex items-center gap-1.5 border border-amber-500/50 bg-amber-500/10 px-3 py-1.5 font-mono-id text-xs uppercase tracking-wider text-amber-400 hover:bg-amber-500/20"
                    >
                      <Ban className="h-3.5 w-3.5" />
                      Block Booking
                    </button>
                  )}

                  <button
                    type="button"
                    onClick={() => openDeleteModal(selectedPatient)}
                    className="inline-flex items-center gap-1.5 border border-rose-500/50 bg-rose-500/10 px-3 py-1.5 font-mono-id text-xs uppercase tracking-wider text-rose-400 hover:bg-rose-500/20"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Delete Patient
                  </button>
                </div>
              )}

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

              {session.role === "patient" && (
                <div>
                  <h4 className="mb-3 flex items-center gap-2 text-sm font-semibold">
                    <MessageSquare className="h-4 w-4 text-[var(--accent)]" />
                    My WhatsApp Notification Status ({myNotifications.length})
                  </h4>
                  {myNotifications.length === 0 ? (
                    <div className="rounded-xl bg-[var(--bg-elevated)] p-4 text-xs text-[var(--text-muted)]">
                      No WhatsApp notifications recorded for your appointments yet.
                    </div>
                  ) : (
                    <div className="space-y-2">
                      {myNotifications.map((n) => (
                        <div
                          key={n.notification_id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3 text-xs"
                        >
                          <div>
                            <div className="font-mono-id font-semibold text-[var(--text-primary)]">
                              {n.appointment_id} · {n.notification_type.replaceAll("_", " ")}
                            </div>
                            <div className="mt-0.5 text-[11px] text-[var(--text-muted)]">
                              {n.created_at}
                              {n.error_message ? ` · ${n.error_message}` : ""}
                            </div>
                          </div>
                          <span
                            className={`border px-2 py-0.5 font-mono-id text-[10px] uppercase ${
                              n.message_status === "failed"
                                ? "border-rose-500/40 bg-rose-500/10 text-rose-400"
                                : n.message_status === "read"
                                  ? "border-sky-500/40 bg-sky-500/10 text-sky-400"
                                  : n.message_status === "delivered"
                                    ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-400"
                                    : "border-[var(--border-strong)] text-[var(--text-primary)]"
                            }`}
                          >
                            {n.message_status}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : (
            <div className="py-12 text-center text-sm text-[var(--text-muted)]">
              Select a patient to inspect their profile and appointment history.
            </div>
          )}
        </div>
      </div>

      {/* Add / Edit Patient Dialog */}
      <dialog ref={formDialogRef} onCancel={closeFormModal}>
        <form onSubmit={handleFormSubmit} className="space-y-4 p-6">
          <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
            <h3 className="font-display text-base font-bold uppercase">
              {editingPatient ? `Edit ${editingPatient.patient_id}` : "Add New Patient"}
            </h3>
            <button type="button" onClick={closeFormModal} aria-label="Close">
              <X className="h-4 w-4" />
            </button>
          </div>
          <div>
            <label className="mb-1 block font-mono-id text-[11px] uppercase text-[var(--text-secondary)]">
              Full Name
            </label>
            <input
              type="text"
              required
              value={formName}
              onChange={(e) => setFormName(e.target.value)}
              className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block font-mono-id text-[11px] uppercase text-[var(--text-secondary)]">
                Age
              </label>
              <input
                type="number"
                min={0}
                max={130}
                value={formAge}
                onChange={(e) => setFormAge(e.target.value)}
                className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
              />
            </div>
            <div>
              <label className="mb-1 block font-mono-id text-[11px] uppercase text-[var(--text-secondary)]">
                Gender
              </label>
              <select
                value={formGender}
                onChange={(e) => setFormGender(e.target.value)}
                className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
              >
                <option value="Male">Male</option>
                <option value="Female">Female</option>
                <option value="Other">Other</option>
              </select>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block font-mono-id text-[11px] uppercase text-[var(--text-secondary)]">
                Phone
              </label>
              <input
                type="tel"
                value={formPhone}
                onChange={(e) => setFormPhone(e.target.value)}
                className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
              />
            </div>
            <div>
              <label className="mb-1 block font-mono-id text-[11px] uppercase text-[var(--text-secondary)]">
                WhatsApp Number
              </label>
              <input
                type="tel"
                value={formWhatsapp}
                onChange={(e) => setFormWhatsapp(e.target.value)}
                placeholder="Optional if same as phone"
                className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
              />
            </div>
          </div>
          <div>
            <label className="mb-1 block font-mono-id text-[11px] uppercase text-[var(--text-secondary)]">
              Email
            </label>
            <input
              type="email"
              value={formEmail}
              onChange={(e) => setFormEmail(e.target.value)}
              className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
            />
          </div>
          {formError && (
            <div className="border border-rose-500/40 bg-rose-500/10 p-2.5 font-mono-id text-xs text-rose-400">
              {formError}
            </div>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={closeFormModal}
              className="border border-[var(--border-subtle)] px-4 py-2 font-mono-id text-xs uppercase"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="volt-btn px-4 py-2 font-mono-id text-xs font-bold uppercase disabled:opacity-50"
            >
              {submitting ? "Saving..." : editingPatient ? "Save Changes" : "Create Patient"}
            </button>
          </div>
        </form>
      </dialog>

      {/* Block Patient Dialog */}
      <dialog ref={blockDialogRef} onCancel={() => blockDialogRef.current?.close()}>
        <form onSubmit={handleBlockSubmit} className="space-y-4 p-6">
          <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
            <h3 className="font-display text-base font-bold uppercase">
              Block Booking — {blockTarget?.patient_name} ({blockTarget?.patient_id})
            </h3>
            <button type="button" onClick={() => blockDialogRef.current?.close()} aria-label="Close">
              <X className="h-4 w-4" />
            </button>
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            Blocking prevents this patient from booking new appointments. Existing appointments will remain intact.
          </p>
          <div>
            <label className="mb-1 block font-mono-id text-[11px] uppercase text-[var(--text-secondary)]">
              Block Reason
            </label>
            <textarea
              required
              minLength={3}
              rows={3}
              value={blockReason}
              onChange={(e) => setBlockReason(e.target.value)}
              placeholder="e.g. Repeated no-shows without cancellation"
              className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
            />
          </div>
          {blockError && (
            <div className="border border-rose-500/40 bg-rose-500/10 p-2.5 font-mono-id text-xs text-rose-400">
              {blockError}
            </div>
          )}
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => blockDialogRef.current?.close()}
              className="border border-[var(--border-subtle)] px-4 py-2 font-mono-id text-xs uppercase"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="border border-amber-500 bg-amber-500 px-4 py-2 font-mono-id text-xs font-bold uppercase text-black disabled:opacity-50"
            >
              {submitting ? "Blocking..." : "Confirm Block"}
            </button>
          </div>
        </form>
      </dialog>

      {/* Delete Patient Confirmation Dialog */}
      <dialog ref={deleteDialogRef} onCancel={() => deleteDialogRef.current?.close()}>
        <div className="space-y-4 p-6">
          <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
            <h3 className="font-display text-base font-bold uppercase text-rose-400">
              Confirm Patient Deletion
            </h3>
            <button type="button" onClick={() => deleteDialogRef.current?.close()} aria-label="Close">
              <X className="h-4 w-4" />
            </button>
          </div>
          <p className="text-sm text-[var(--text-secondary)]">
            Are you sure you want to delete{" "}
            <strong className="text-[var(--text-primary)]">
              {deleteTarget?.patient_name} ({deleteTarget?.patient_id})
            </strong>
            ?
          </p>
          <p className="border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3 text-xs text-[var(--text-muted)]">
            {(deleteTarget?.appointment_count ?? history.length) > 0
              ? `This patient has ${deleteTarget?.appointment_count ?? history.length} appointment record(s), so their profile will be deactivated (soft-deleted) in hospital.db to preserve appointment and audit history.`
              : "This patient has no appointment history and will be permanently deleted from hospital.db."}
          </p>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => deleteDialogRef.current?.close()}
              className="border border-[var(--border-subtle)] px-4 py-2 font-mono-id text-xs uppercase"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={() => void handleDeleteConfirm()}
              className="border border-rose-500 bg-rose-500 px-4 py-2 font-mono-id text-xs font-bold uppercase text-white disabled:opacity-50"
            >
              {submitting ? "Deleting..." : "Delete Patient"}
            </button>
          </div>
        </div>
      </dialog>
    </div>
  );
}

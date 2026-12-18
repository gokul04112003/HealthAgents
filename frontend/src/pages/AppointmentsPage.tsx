import { useEffect, useId, useRef, useState } from "react";
import {
  Calendar,
  CalendarPlus,
  CheckCircle2,
  List,
  RefreshCw,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";
import { EditorialPageHeader } from "../components/MotionPrimitives";
import { useAuth } from "../hooks/useAuth";
import { hospitalApi } from "../services/api";
import type { Appointment, ScheduleSlot } from "../types/hospital";

export function AppointmentsPage() {
  const { session, openAuthModal } = useAuth();
  const [appointments, setAppointments] = useState<Appointment[]>([]);
  const [availableSlots, setAvailableSlots] = useState<ScheduleSlot[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [dateFilter, setDateFilter] = useState("");
  const [viewMode, setViewMode] = useState<"table" | "calendar">("table");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Native <dialog> modal state for Book / Reschedule / Cancel with mandatory confirmation step
  const dialogRef = useRef<HTMLDialogElement>(null);
  const modalTitleId = useId();
  const [modalAction, setModalAction] = useState<"book" | "reschedule" | "cancel" | null>(null);
  const [targetAppt, setTargetAppt] = useState<Appointment | null>(null);
  const [formPatientId, setFormPatientId] = useState("");
  const [formSlotId, setFormSlotId] = useState("");
  const [formReason, setFormReason] = useState("");
  const [confirmationPreview, setConfirmationPreview] = useState<Record<string, unknown> | null>(null);
  const [confirmationMsg, setConfirmationMsg] = useState<string | null>(null);
  const [modalError, setModalError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const loadData = async () => {
    if (!session) return;
    setLoading(true);
    setError(null);
    try {
      const [appts, slots] = await Promise.all([
        hospitalApi.getAppointments({
          status: statusFilter || undefined,
          schedule_date: dateFilter || undefined,
        }),
        hospitalApi.getAvailableSlots({ include_past: false }),
      ]);
      setAppointments(appts);
      setAvailableSlots(slots);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load appointments");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session, statusFilter, dateFilter]);

  const openActionModal = (
    action: "book" | "reschedule" | "cancel",
    appt?: Appointment
  ) => {
    setModalAction(action);
    setTargetAppt(appt ?? null);
    setFormPatientId(session?.patient_id ?? "P106");
    setFormSlotId(availableSlots[0]?.schedule_id ?? "");
    setFormReason(action === "cancel" ? "Cancelled by patient" : "Consultation");
    setConfirmationPreview(null);
    setConfirmationMsg(null);
    setModalError(null);
    dialogRef.current?.showModal();
  };

  const closeActionModal = () => {
    if (dialogRef.current) {
      dialogRef.current.returnValue = "";
      dialogRef.current.close();
    }
    setModalAction(null);
  };

  const handleModalSubmit = async (confirmed: boolean) => {
    if (!modalAction) return;
    setSubmitting(true);
    setModalError(null);
    try {
      if (modalAction === "book") {
        const res = await hospitalApi.bookAppointment({
          patient_id: formPatientId,
          schedule_id: formSlotId,
          reason: formReason,
          confirmed,
        });
        if (res.requires_confirmation) {
          setConfirmationPreview(res.confirmation_details ?? {});
          setConfirmationMsg(res.message ?? "Please confirm booking.");
        } else if (res.executed) {
          setNotice(res.message ?? "Appointment booked.");
          closeActionModal();
          await loadData();
        }
      } else if (modalAction === "reschedule" && targetAppt) {
        const res = await hospitalApi.rescheduleAppointment(targetAppt.appointment_id, {
          new_schedule_id: formSlotId,
          reason: formReason,
          confirmed,
        });
        if (res.requires_confirmation) {
          setConfirmationPreview(res.confirmation_details ?? {});
          setConfirmationMsg(res.message ?? "Please confirm rescheduling.");
        } else if (res.executed) {
          setNotice(res.message ?? "Appointment rescheduled.");
          closeActionModal();
          await loadData();
        }
      } else if (modalAction === "cancel" && targetAppt) {
        const res = await hospitalApi.cancelAppointment(targetAppt.appointment_id, {
          reason: formReason,
          confirmed,
        });
        if (res.requires_confirmation) {
          setConfirmationPreview(res.confirmation_details ?? {});
          setConfirmationMsg(res.message ?? "Please confirm cancellation.");
        } else if (res.executed) {
          setNotice(res.message ?? "Appointment cancelled.");
          closeActionModal();
          await loadData();
        }
      }
    } catch (err) {
      setModalError(err instanceof Error ? err.message : "Operation failed");
    } finally {
      setSubmitting(false);
    }
  };

  if (!session) {
    return (
      <div className="surface-card mx-auto max-w-lg rounded-2xl p-8 text-center">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--accent-soft)] text-[var(--accent-text)]">
          <ShieldCheck className="h-6 w-6" />
        </div>
        <h2 className="font-display mt-4 text-lg font-semibold">
          Authentication Required for Appointment Records
        </h2>
        <p className="mt-2 text-sm text-[var(--text-secondary)]">
          To protect patient privacy, verify your Patient ID or sign in as Hospital Staff to view and manage appointments.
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

  const groupedByDate = appointments.reduce<Record<string, Appointment[]>>((acc, a) => {
    const key = a.schedule_date ?? "Unscheduled";
    (acc[key] ??= []).push(a);
    return acc;
  }, {});

  return (
    <div className="space-y-5">
      <EditorialPageHeader
        kicker="/ 04 — SCHEDULING & BOOKINGS"
        title="Appointment Ledger"
        meta={`${appointments.length} RECORDS`}
      />
      {/* Toolbar */}
      <div className="surface-card flex flex-wrap items-center justify-between gap-3 rounded-2xl p-4">
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Filter by appointment status"
            className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
          >
            <option value="">All Statuses</option>
            <option value="Booked">Booked</option>
            <option value="Cancelled">Cancelled</option>
          </select>

          <input
            type="date"
            value={dateFilter}
            onChange={(e) => setDateFilter(e.target.value)}
            aria-label="Filter by date"
            className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
          />

          <div className="inline-flex rounded-xl bg-[var(--bg-elevated)] p-1">
            <button
              type="button"
              onClick={() => setViewMode("table")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium ${
                viewMode === "table" ? "bg-[var(--bg-surface)] shadow-xs" : "text-[var(--text-muted)]"
              }`}
            >
              <List className="h-3.5 w-3.5" />
              Table
            </button>
            <button
              type="button"
              onClick={() => setViewMode("calendar")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium ${
                viewMode === "calendar" ? "bg-[var(--bg-surface)] shadow-xs" : "text-[var(--text-muted)]"
              }`}
            >
              <Calendar className="h-3.5 w-3.5" />
              Calendar
            </button>
          </div>
        </div>

        <button
          type="button"
          onClick={() => openActionModal("book")}
          className="inline-flex items-center gap-2 rounded-xl bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--accent-hover)]"
        >
          <CalendarPlus className="h-4 w-4" />
          Book Appointment
        </button>
      </div>

      {notice && (
        <div className="flex items-center justify-between rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs font-medium text-emerald-700 dark:text-emerald-300">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice(null)} aria-label="Dismiss notice">
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-600 dark:text-rose-400">
          {error}
        </div>
      )}

      {loading ? (
        <div className="surface-card h-56 animate-pulse rounded-2xl" />
      ) : viewMode === "table" ? (
        <div className="surface-card overflow-hidden rounded-2xl">
          <div
            tabIndex={0}
            role="region"
            aria-labelledby="appointments-caption"
            className="table-wrapper"
          >
            <table className="clinical-table clinical-table--responsive text-left text-sm">
              <caption id="appointments-caption" className="sr-only">
                Hospital Appointments Table
              </caption>
              <thead>
                <tr className="border-b border-[var(--border-subtle)] text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  <th className="px-4 py-3">ID</th>
                  <th className="px-4 py-3">Patient</th>
                  <th className="px-4 py-3">Doctor</th>
                  <th className="px-4 py-3">Date &amp; Time</th>
                  <th className="px-4 py-3">Reason</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {appointments.map((appt) => (
                  <tr key={appt.appointment_id} className="hover:bg-[var(--bg-elevated)]/50">
                    <th className="font-mono-id px-4 py-3 text-xs font-semibold">
                      {appt.appointment_id}
                    </th>
                    <td data-label="Patient" className="px-4 py-3">
                      <div className="font-medium">{appt.patient_name ?? appt.patient_id}</div>
                      <div className="font-mono-id text-[11px] text-[var(--text-muted)]">
                        {appt.patient_id}
                      </div>
                    </td>
                    <td data-label="Doctor" className="px-4 py-3">
                      <div className="font-medium">{appt.doctor_name}</div>
                      <div className="text-xs text-[var(--text-muted)]">
                        {appt.department_name}
                      </div>
                    </td>
                    <td data-label="Date & Time" className="px-4 py-3 text-xs">
                      <div className="font-semibold">{appt.schedule_date}</div>
                      <div className="text-[var(--text-muted)]">
                        {appt.start_time} – {appt.end_time}
                      </div>
                    </td>
                    <td data-label="Reason" className="px-4 py-3 text-xs text-[var(--text-secondary)]">
                      {appt.reason ?? "—"}
                    </td>
                    <td data-label="Status" className="px-4 py-3">
                      <span
                        className={`inline-block rounded-md px-2 py-0.5 text-xs font-semibold ${
                          appt.appointment_status === "Booked"
                            ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
                            : "bg-rose-500/15 text-rose-600 dark:text-rose-400"
                        }`}
                      >
                        {appt.appointment_status}
                      </span>
                    </td>
                    <td data-label="Actions" className="px-4 py-3 text-right">
                      {appt.appointment_status === "Booked" && (
                        <div className="inline-flex gap-2">
                          <button
                            type="button"
                            onClick={() => openActionModal("reschedule", appt)}
                            className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-subtle)] px-2.5 py-1 text-xs font-medium hover:bg-[var(--bg-elevated)]"
                          >
                            <RefreshCw className="h-3 w-3" />
                            Reschedule
                          </button>
                          <button
                            type="button"
                            onClick={() => openActionModal("cancel", appt)}
                            className="inline-flex items-center gap-1 rounded-lg border border-rose-500/30 px-2.5 py-1 text-xs font-medium text-rose-600 hover:bg-rose-500/10 dark:text-rose-400"
                          >
                            <XCircle className="h-3 w-3" />
                            Cancel
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {Object.entries(groupedByDate).map(([dateKey, list]) => (
            <div key={dateKey} className="surface-card rounded-2xl p-4">
              <div className="mb-3 flex items-center justify-between border-b border-[var(--border-subtle)] pb-2">
                <span className="font-display text-sm font-semibold">{dateKey}</span>
                <span className="text-xs text-[var(--text-muted)]">{list.length} item(s)</span>
              </div>
              <div className="space-y-2.5">
                {list.map((a) => (
                  <div
                    key={a.appointment_id}
                    className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3 text-xs"
                  >
                    <div className="flex items-center justify-between font-semibold">
                      <span>{a.start_time} – {a.end_time}</span>
                      <span className="font-mono-id">{a.appointment_id}</span>
                    </div>
                    <div className="mt-1 text-[var(--text-secondary)]">
                      {a.doctor_name} · {a.patient_name ?? a.patient_id}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Native <dialog> for Confirmation-Gated Appointment Operations */}
      <dialog
        ref={dialogRef}
        aria-labelledby={modalTitleId}
        onClose={closeActionModal}
      >
        <div className="p-6">
          <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
            <h2 id={modalTitleId} className="font-display text-lg font-semibold capitalize">
              {modalAction ? `${modalAction} Appointment` : "Appointment Action"}
            </h2>
            <button
              type="button"
              onClick={closeActionModal}
              aria-label="Close appointment dialog"
              className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-elevated)]"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="mt-4 space-y-4">
            {!confirmationPreview ? (
              <>
                {modalAction === "book" && session.role === "staff" && (
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                      Patient ID
                    </label>
                    <input
                      type="text"
                      value={formPatientId}
                      onChange={(e) => setFormPatientId(e.target.value)}
                      className="font-mono-id w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
                    />
                  </div>
                )}

                {(modalAction === "book" || modalAction === "reschedule") && (
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                      Select Available Slot
                    </label>
                    <select
                      value={formSlotId}
                      onChange={(e) => setFormSlotId(e.target.value)}
                      className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
                    >
                      {availableSlots.map((s) => (
                        <option key={s.schedule_id} value={s.schedule_id}>
                          {s.schedule_date} {s.start_time} · {s.doctor_name} ({s.department_name})
                        </option>
                      ))}
                    </select>
                  </div>
                )}

                <div>
                  <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                    Reason
                  </label>
                  <input
                    type="text"
                    value={formReason}
                    onChange={(e) => setFormReason(e.target.value)}
                    className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
                  />
                </div>
              </>
            ) : (
              <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs">
                <div className="font-semibold text-amber-700 dark:text-amber-300">
                  {confirmationMsg}
                </div>
                <pre className="mt-2 overflow-x-auto whitespace-pre-wrap text-[11px] text-[var(--text-secondary)]">
                  {JSON.stringify(confirmationPreview, null, 2)}
                </pre>
              </div>
            )}

            {modalError && (
              <div className="rounded-lg bg-rose-500/10 px-3 py-2 text-xs text-rose-600 dark:text-rose-400">
                {modalError}
              </div>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                autoFocus={modalAction === "cancel"}
                onClick={closeActionModal}
                className="rounded-lg border border-[var(--border-subtle)] px-4 py-2 text-sm font-medium"
              >
                Close
              </button>
              {!confirmationPreview ? (
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => void handleModalSubmit(false)}
                  className="rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-60"
                >
                  {submitting ? "Validating..." : "Review & Confirm"}
                </button>
              ) : (
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => void handleModalSubmit(true)}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-60"
                >
                  <CheckCircle2 className="h-4 w-4" />
                  {submitting ? "Saving..." : "Confirm & Save"}
                </button>
              )}
            </div>
          </div>
        </div>
      </dialog>
    </div>
  );
}

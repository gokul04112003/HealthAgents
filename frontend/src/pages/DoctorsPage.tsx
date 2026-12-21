import { useEffect, useId, useRef, useState } from "react";
import {
  Calendar,
  CalendarPlus,
  Pencil,
  Phone,
  Plus,
  Search,
  Stethoscope,
  Trash2,
  X,
} from "lucide-react";
import { AnimatePresence, motion } from "framer-motion";
import { EditorialPageHeader, KineticCard, staggerContainer } from "../components/MotionPrimitives";
import { useAuth } from "../hooks/useAuth";
import { hospitalApi } from "../services/api";
import type { Department, Doctor, ScheduleSlot, Specialization } from "../types/hospital";

export function DoctorsPage() {
  const { session } = useAuth();
  const isStaff = session?.role === "staff";
  const isDoctor = session?.role === "doctor";

  const [doctors, setDoctors] = useState<Doctor[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [specializationsList, setSpecializationsList] = useState<Specialization[]>([]);
  const [query, setQuery] = useState("");
  const [selectedDept, setSelectedDept] = useState("");
  const [selectedSpec, setSelectedSpec] = useState("");
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<string | null>(null);
  const [pageError, setPageError] = useState<string | null>(null);

  // Schedule panel
  const [activeDoctor, setActiveDoctor] = useState<Doctor | null>(null);
  const [schedule, setSchedule] = useState<ScheduleSlot[]>([]);
  const [scheduleDate, setScheduleDate] = useState("");
  const [schedLoading, setSchedLoading] = useState(false);

  // Doctor modal
  const docDialogRef = useRef<HTMLDialogElement>(null);
  const docTitleId = useId();
  const [editingDoctor, setEditingDoctor] = useState<Doctor | null>(null);
  const [docName, setDocName] = useState("");
  const [docSpec, setDocSpec] = useState("");
  const [docDeptId, setDocDeptId] = useState("");
  const [docQual, setDocQual] = useState("");
  const [docFee, setDocFee] = useState("600");
  const [docPhone, setDocPhone] = useState("");
  const [docModalErr, setDocModalErr] = useState<string | null>(null);
  const [savingDoc, setSavingDoc] = useState(false);

  // Schedule slot modal (Add single / Bulk)
  const slotDialogRef = useRef<HTMLDialogElement>(null);
  const slotTitleId = useId();
  const [slotMode, setSlotMode] = useState<"single" | "bulk">("single");
  const [slotStartDate, setSlotStartDate] = useState("2026-12-18");
  const [slotEndDate, setSlotEndDate] = useState("2026-12-21");
  const [slotStartTime, setSlotStartTime] = useState("09:00");
  const [slotEndTime, setSlotEndTime] = useState("09:30");
  const [slotErr, setSlotErr] = useState<string | null>(null);
  const [savingSlot, setSavingSlot] = useState(false);

  const loadMetadata = async () => {
    const [depts, specs] = await Promise.all([
      hospitalApi.getDepartments(),
      hospitalApi.getSpecializations(),
    ]);
    setDepartments(depts);
    setSpecializationsList(specs);
  };

  const loadDoctors = async () => {
    setLoading(true);
    try {
      const data = await hospitalApi.getDoctors({
        query: query || undefined,
        department: selectedDept || undefined,
        specialization: selectedSpec || undefined,
      });
      setDoctors(data);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadMetadata();
  }, []);

  useEffect(() => {
    void loadDoctors();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, selectedDept, selectedSpec]);

  const openSchedule = async (doc: Doctor, dateFilter = "") => {
    setActiveDoctor(doc);
    setScheduleDate(dateFilter);
    setSchedLoading(true);
    try {
      const slots = await hospitalApi.getDoctorSchedule(doc.doctor_id, dateFilter || undefined);
      setSchedule(slots);
    } finally {
      setSchedLoading(false);
    }
  };

  const openDoctorModal = (doc?: Doctor) => {
    setEditingDoctor(doc ?? null);
    setDocName(doc?.doctor_name ?? "");
    setDocSpec(doc?.specialization ?? (specializationsList[0]?.specialization_name ?? ""));
    setDocDeptId(doc?.department_id ?? (departments[0]?.department_id ?? ""));
    setDocQual(doc?.qualification ?? "");
    setDocFee(doc?.consultation_fee !== null && doc?.consultation_fee !== undefined ? String(doc.consultation_fee) : "600");
    setDocPhone(doc?.phone ?? "");
    setDocModalErr(null);
    docDialogRef.current?.showModal();
  };

  const closeDoctorModal = () => {
    if (docDialogRef.current) {
      docDialogRef.current.returnValue = "";
      docDialogRef.current.close();
    }
  };

  const handleSaveDoctor = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingDoc(true);
    setDocModalErr(null);
    try {
      if (editingDoctor) {
        const res = await hospitalApi.updateDoctor(editingDoctor.doctor_id, {
          doctor_name: docName,
          specialization: docSpec,
          department_id: docDeptId || null,
          qualification: docQual || null,
          consultation_fee: docFee ? Number(docFee) : null,
          phone: docPhone || null,
        });
        setNotice(res.message ?? "Doctor updated.");
      } else {
        const res = await hospitalApi.createDoctor({
          doctor_name: docName,
          specialization: docSpec,
          department_id: docDeptId || null,
          qualification: docQual || null,
          consultation_fee: docFee ? Number(docFee) : null,
          phone: docPhone || null,
        });
        setNotice(res.message ?? "Doctor added.");
      }
      closeDoctorModal();
      await Promise.all([loadDoctors(), loadMetadata()]);
    } catch (err) {
      setDocModalErr(err instanceof Error ? err.message : "Failed to save doctor");
    } finally {
      setSavingDoc(false);
    }
  };

  const handleDeleteDoctor = async (doc: Doctor) => {
    setPageError(null);
    try {
      const res = await hospitalApi.deleteDoctor(doc.doctor_id);
      setNotice(res.message ?? `Deleted ${doc.doctor_name}`);
      if (activeDoctor?.doctor_id === doc.doctor_id) setActiveDoctor(null);
      await loadDoctors();
    } catch (err) {
      setPageError(err instanceof Error ? err.message : "Delete failed");
    }
  };

  const openSlotModal = (mode: "single" | "bulk") => {
    setSlotMode(mode);
    setSlotErr(null);
    slotDialogRef.current?.showModal();
  };

  const closeSlotModal = () => {
    if (slotDialogRef.current) {
      slotDialogRef.current.returnValue = "";
      slotDialogRef.current.close();
    }
  };

  const handleSaveSlots = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeDoctor) return;
    setSavingSlot(true);
    setSlotErr(null);
    try {
      if (slotMode === "single") {
        const res = await hospitalApi.createScheduleSlot({
          doctor_id: activeDoctor.doctor_id,
          schedule_date: slotStartDate,
          start_time: slotStartTime,
          end_time: slotEndTime,
        });
        setNotice(res.message ?? "Schedule slot added.");
      } else {
        const res = await hospitalApi.createBulkScheduleSlots({
          doctor_id: activeDoctor.doctor_id,
          start_date: slotStartDate,
          end_date: slotEndDate,
        });
        setNotice(res.message ?? "Bulk slots generated.");
      }
      closeSlotModal();
      await openSchedule(activeDoctor, scheduleDate);
    } catch (err) {
      setSlotErr(err instanceof Error ? err.message : "Failed to create schedule slot(s)");
    } finally {
      setSavingSlot(false);
    }
  };

  const handleToggleSlotStatus = async (slot: ScheduleSlot) => {
    if (!activeDoctor || slot.availability_status === "Booked") return;
    setPageError(null);
    try {
      const nextStatus = slot.availability_status === "Available" ? "Blocked" : "Available";
      const res = await hospitalApi.updateScheduleSlot(slot.schedule_id, {
        availability_status: nextStatus,
      });
      setNotice(res.message ?? `Slot ${slot.schedule_id} marked ${nextStatus}.`);
      await openSchedule(activeDoctor, scheduleDate);
    } catch (err) {
      setPageError(err instanceof Error ? err.message : "Failed to update slot");
    }
  };

  const handleDeleteSlot = async (slot: ScheduleSlot) => {
    if (!activeDoctor) return;
    setPageError(null);
    try {
      const res = await hospitalApi.deleteScheduleSlot(slot.schedule_id);
      setNotice(res.message ?? `Deleted slot ${slot.schedule_id}`);
      await openSchedule(activeDoctor, scheduleDate);
    } catch (err) {
      setPageError(err instanceof Error ? err.message : "Failed to delete slot");
    }
  };

  const specOptions = Array.from(
    new Set([
      ...specializationsList.map((s) => s.specialization_name),
      ...doctors.map((d) => d.specialization),
    ])
  );

  return (
    <div className="space-y-6">
      <EditorialPageHeader
        kicker="/ 03 — CLINICIAN ROSTER"
        title="Doctor Directory"
        meta={`${doctors.length} DOCTORS MATCHED`}
      />
      {/* Filters & Admin Add Doctor */}
      <div className="surface-card flex flex-col gap-3 rounded-2xl p-4 lg:flex-row lg:items-center">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by doctor name, qualification, or keyword..."
            className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] py-2 pl-9 pr-3 text-sm outline-none focus:border-[var(--accent)]"
          />
        </div>
        <select
          value={selectedDept}
          onChange={(e) => setSelectedDept(e.target.value)}
          aria-label="Filter by department"
          className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--accent)]"
        >
          <option value="">All Departments</option>
          {departments.map((d) => (
            <option key={d.department_id} value={d.department_name}>
              {d.department_name}
            </option>
          ))}
        </select>
        <select
          value={selectedSpec}
          onChange={(e) => setSelectedSpec(e.target.value)}
          aria-label="Filter by specialization"
          className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--accent)]"
        >
          <option value="">All Specializations</option>
          {specOptions.map((spec) => (
            <option key={spec} value={spec}>
              {spec}
            </option>
          ))}
        </select>
        {isStaff && (
          <motion.button
            whileHover={{ scale: 1.03 }}
            whileTap={{ scale: 0.97 }}
            type="button"
            onClick={() => openDoctorModal()}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--accent-hover)]"
          >
            <Plus className="h-4 w-4" />
            Add Doctor
          </motion.button>
        )}
      </div>

      {notice && (
        <div className="flex items-center justify-between rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-700 dark:text-emerald-300">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice(null)} aria-label="Dismiss notice">
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {pageError && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-600 dark:text-rose-400">
          {pageError}
        </div>
      )}

      {/* Doctor Cards */}
      {loading ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {[1, 2, 3].map((i) => (
            <div key={i} className="surface-card h-44 animate-pulse rounded-2xl" />
          ))}
        </div>
      ) : doctors.length === 0 ? (
        <div className="surface-card rounded-2xl p-8 text-center text-sm text-[var(--text-muted)]">
          No doctors matched the selected filters.
        </div>
      ) : (
        <motion.div
          variants={staggerContainer}
          initial="hidden"
          animate="show"
          className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3"
        >
          {doctors.map((doc) => (
            <KineticCard key={doc.doctor_id} className="flex flex-col justify-between rounded-2xl p-5">
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-3">
                    <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[var(--accent-soft)] text-[var(--accent-text)]">
                      <Stethoscope className="h-5 w-5" />
                    </div>
                    <div>
                      <h3 className="font-display text-base font-semibold">{doc.doctor_name}</h3>
                      <div className="text-xs text-[var(--accent-text)]">{doc.specialization}</div>
                    </div>
                  </div>
                  <div className="flex items-center gap-1">
                    <span className="font-mono-id rounded-md bg-[var(--bg-elevated)] px-2 py-0.5 text-[11px] text-[var(--text-muted)]">
                      {doc.doctor_id}
                    </span>
                    {isStaff && (
                      <>
                        <button
                          type="button"
                          aria-label={`Edit ${doc.doctor_name}`}
                          onClick={() => openDoctorModal(doc)}
                          className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--bg-elevated)] hover:text-[var(--text-primary)]"
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label={`Delete ${doc.doctor_name}`}
                          onClick={() => void handleDeleteDoctor(doc)}
                          className="rounded p-1 text-rose-500 hover:bg-rose-500/10"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </>
                    )}
                  </div>
                </div>

                <dl className="mt-4 space-y-1.5 text-xs text-[var(--text-secondary)]">
                  <div className="flex justify-between">
                    <dt className="text-[var(--text-muted)]">Department</dt>
                    <dd className="font-medium">{doc.department_name ?? "—"}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-[var(--text-muted)]">Qualification</dt>
                    <dd className="font-medium">{doc.qualification ?? "—"}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-[var(--text-muted)]">Consultation Fee</dt>
                    <dd className="font-semibold">₹{doc.consultation_fee ?? "—"}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-[var(--text-muted)]">Phone</dt>
                    <dd className="inline-flex items-center gap-1">
                      <Phone className="h-3 w-3" /> {doc.phone ?? "—"}
                    </dd>
                  </div>
                </dl>
              </div>

              <motion.button
                whileTap={{ scale: 0.98 }}
                type="button"
                onClick={() => void openSchedule(doc)}
                className="mt-5 inline-flex w-full items-center justify-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-2 text-xs font-semibold text-[var(--text-primary)] hover:border-[var(--accent)] hover:text-[var(--accent-text)]"
              >
                <Calendar className="h-3.5 w-3.5" />
                {isStaff || (isDoctor && doc.doctor_id === session?.doctor_id)
                  ? "Manage Schedule & Availability"
                  : "View Schedule & Availability"}
              </motion.button>
            </KineticCard>
          ))}
        </motion.div>
      )}

      {/* Animated Slide-over Schedule Inspector & Admin Slot Editor */}
      <AnimatePresence>
        {activeDoctor && (
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 12 }}
            className="surface-card rounded-2xl p-5"
          >
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-4">
              <div>
                <h3 className="font-display text-base font-semibold">
                  {activeDoctor.doctor_name} — Schedule Slots
                </h3>
                <p className="text-xs text-[var(--text-muted)]">
                  {activeDoctor.specialization} · {activeDoctor.department_name}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {(isStaff || (isDoctor && activeDoctor.doctor_id === session?.doctor_id)) && (
                  <>
                    <button
                      type="button"
                      onClick={() => openSlotModal("single")}
                      className="inline-flex items-center gap-1 rounded-lg bg-[var(--accent)] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)]"
                    >
                      <Plus className="h-3.5 w-3.5" />
                      Add Slot
                    </button>
                    <button
                      type="button"
                      onClick={() => openSlotModal("bulk")}
                      className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5 text-xs font-semibold hover:border-[var(--accent)]"
                    >
                      <CalendarPlus className="h-3.5 w-3.5 text-[var(--accent)]" />
                      Bulk Generate
                    </button>
                  </>
                )}
                <input
                  type="date"
                  value={scheduleDate}
                  onChange={(e) => void openSchedule(activeDoctor, e.target.value)}
                  aria-label="Filter schedule by date"
                  className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
                />
                <button
                  type="button"
                  onClick={() => setActiveDoctor(null)}
                  aria-label="Close schedule panel"
                  className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-elevated)]"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>

            {schedLoading ? (
              <div className="py-6 text-center text-xs text-[var(--text-muted)]">Loading schedule...</div>
            ) : schedule.length === 0 ? (
              <div className="py-6 text-center text-xs text-[var(--text-muted)]">
                No schedule slots found for this filter.
              </div>
            ) : (
              <div className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-2 md:grid-cols-4">
                {schedule.map((slot) => (
                  <motion.div
                    key={slot.schedule_id}
                    layout
                    whileHover={{ scale: 1.02 }}
                    className={`rounded-xl border p-3 text-xs ${
                      slot.availability_status === "Available"
                        ? "border-emerald-500/30 bg-emerald-500/5"
                        : slot.availability_status === "Blocked"
                        ? "border-slate-500/30 bg-slate-500/10"
                        : "border-amber-500/30 bg-amber-500/5"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold">{slot.schedule_date}</span>
                      {(isStaff || (isDoctor && activeDoctor.doctor_id === session?.doctor_id)) &&
                        slot.availability_status !== "Booked" && (
                        <button
                          type="button"
                          aria-label={`Delete ${slot.schedule_id}`}
                          onClick={() => void handleDeleteSlot(slot)}
                          className="rounded p-0.5 text-rose-500 hover:bg-rose-500/10"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      )}
                    </div>
                    <div className="mt-0.5 text-[var(--text-secondary)]">
                      {slot.start_time} – {slot.end_time}
                    </div>
                    <div className="mt-1.5 flex items-center justify-between">
                      <span className="font-mono-id text-[10px] text-[var(--text-muted)]">
                        {slot.schedule_id}
                      </span>
                      <button
                        type="button"
                        disabled={
                          !(isStaff || (isDoctor && activeDoctor.doctor_id === session?.doctor_id)) ||
                          slot.availability_status === "Booked"
                        }
                        onClick={() => void handleToggleSlotStatus(slot)}
                        title={
                          (isStaff || (isDoctor && activeDoctor.doctor_id === session?.doctor_id)) &&
                          slot.availability_status !== "Booked"
                            ? "Click to toggle Available / Blocked"
                            : undefined
                        }
                        className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                          slot.availability_status === "Available"
                            ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
                            : slot.availability_status === "Blocked"
                            ? "bg-slate-500/20 text-slate-500 dark:text-slate-300"
                            : "bg-amber-500/15 text-amber-600 dark:text-amber-400"
                        }`}
                      >
                        {slot.availability_status}
                      </button>
                    </div>
                  </motion.div>
                ))}
              </div>
            )}
          </motion.div>
        )}
      </AnimatePresence>

      {/* Doctor Create/Edit Modal */}
      <dialog ref={docDialogRef} aria-labelledby={docTitleId} onClose={closeDoctorModal}>
        <div className="p-6">
          <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
            <h2 id={docTitleId} className="font-display text-lg font-semibold">
              {editingDoctor ? "Edit Doctor Profile" : "Add New Doctor"}
            </h2>
            <button type="button" onClick={closeDoctorModal} aria-label="Close">
              <X className="h-4 w-4 text-[var(--text-muted)]" />
            </button>
          </div>
          <form onSubmit={handleSaveDoctor} className="mt-4 space-y-3.5">
            <div>
              <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                Doctor Name
              </label>
              <input
                type="text"
                required
                autoFocus
                value={docName}
                onChange={(e) => setDocName(e.target.value)}
                placeholder="Enter doctor name"
                className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
              />
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                  Department
                </label>
                <select
                  value={docDeptId}
                  onChange={(e) => setDocDeptId(e.target.value)}
                  className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
                >
                  <option value="">Unassigned</option>
                  {departments.map((d) => (
                    <option key={d.department_id} value={d.department_id}>
                      {d.department_name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                  Specialization
                </label>
                <input
                  type="text"
                  required
                  list="spec-suggestions"
                  value={docSpec}
                  onChange={(e) => setDocSpec(e.target.value)}
                  placeholder="Enter specialization"
                  className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
                />
                <datalist id="spec-suggestions">
                  {specOptions.map((s) => (
                    <option key={s} value={s} />
                  ))}
                </datalist>
              </div>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                  Qualification
                </label>
                <input
                  type="text"
                  value={docQual}
                  onChange={(e) => setDocQual(e.target.value)}
                  placeholder="Enter qualification"
                  className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                  Fee (₹)
                </label>
                <input
                  type="number"
                  min={0}
                  value={docFee}
                  onChange={(e) => setDocFee(e.target.value)}
                  className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                  Phone
                </label>
                <input
                  type="tel"
                  value={docPhone}
                  onChange={(e) => setDocPhone(e.target.value)}
                  placeholder="Enter phone number"
                  className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
                />
              </div>
            </div>
            {docModalErr && (
              <div className="rounded-lg bg-rose-500/10 px-3 py-2 text-xs text-rose-600 dark:text-rose-400">
                {docModalErr}
              </div>
            )}
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={closeDoctorModal}
                className="rounded-lg border border-[var(--border-subtle)] px-4 py-2 text-sm font-medium"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={savingDoc}
                className="rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-60"
              >
                {savingDoc ? "Saving..." : "Save Doctor"}
              </button>
            </div>
          </form>
        </div>
      </dialog>

      {/* Schedule Slot Modal (Single or Bulk) */}
      <dialog ref={slotDialogRef} aria-labelledby={slotTitleId} onClose={closeSlotModal}>
        <div className="p-6">
          <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
            <h2 id={slotTitleId} className="font-display text-lg font-semibold">
              {slotMode === "single" ? "Add Schedule Slot" : "Bulk Generate Slots (09:00–12:30)"}
            </h2>
            <button type="button" onClick={closeSlotModal} aria-label="Close">
              <X className="h-4 w-4 text-[var(--text-muted)]" />
            </button>
          </div>
          <form onSubmit={handleSaveSlots} className="mt-4 space-y-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                  {slotMode === "single" ? "Schedule Date" : "Start Date"}
                </label>
                <input
                  type="date"
                  required
                  value={slotStartDate}
                  onChange={(e) => setSlotStartDate(e.target.value)}
                  className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
                />
              </div>
              {slotMode === "bulk" && (
                <div>
                  <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                    End Date
                  </label>
                  <input
                    type="date"
                    required
                    value={slotEndDate}
                    onChange={(e) => setSlotEndDate(e.target.value)}
                    className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
                  />
                </div>
              )}
            </div>

            {slotMode === "single" && (
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                    Start Time
                  </label>
                  <input
                    type="time"
                    required
                    value={slotStartTime}
                    onChange={(e) => setSlotStartTime(e.target.value)}
                    className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                    End Time
                  </label>
                  <input
                    type="time"
                    required
                    value={slotEndTime}
                    onChange={(e) => setSlotEndTime(e.target.value)}
                    className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
                  />
                </div>
              </div>
            )}

            {slotErr && (
              <div className="rounded-lg bg-rose-500/10 px-3 py-2 text-xs text-rose-600 dark:text-rose-400">
                {slotErr}
              </div>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={closeSlotModal}
                className="rounded-lg border border-[var(--border-subtle)] px-4 py-2 text-sm font-medium"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={savingSlot}
                className="rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-60"
              >
                {savingSlot ? "Creating..." : "Create Slot(s)"}
              </button>
            </div>
          </form>
        </div>
      </dialog>
    </div>
  );
}

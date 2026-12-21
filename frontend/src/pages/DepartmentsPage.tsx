import { useEffect, useId, useRef, useState } from "react";
import {
  Award,
  Building2,
  Pencil,
  Plus,
  ShieldCheck,
  Stethoscope,
  Trash2,
  X,
} from "lucide-react";
import { motion } from "framer-motion";
import { EditorialPageHeader, KineticCard, staggerContainer } from "../components/MotionPrimitives";
import { useAuth } from "../hooks/useAuth";
import { hospitalApi } from "../services/api";
import type { AnalyticsData, Department, Doctor, Specialization } from "../types/hospital";

export function DepartmentsPage() {
  const { session, openAuthModal } = useAuth();
  const isStaff = session?.role === "staff";

  const [departments, setDepartments] = useState<Department[]>([]);
  const [specializations, setSpecializations] = useState<Specialization[]>([]);
  const [doctors, setDoctors] = useState<Doctor[]>([]);
  const [analytics, setAnalytics] = useState<AnalyticsData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [modalKind, setModalKind] = useState<"dept" | "spec" | null>(null);
  const [editingDept, setEditingDept] = useState<Department | null>(null);
  const [editingSpec, setEditingSpec] = useState<Specialization | null>(null);

  const [nameInput, setNameInput] = useState("");
  const [descInput, setDescInput] = useState("");
  const [deptIdInput, setDeptIdInput] = useState("");
  const [saving, setSaving] = useState(false);

  const loadAll = async () => {
    setLoading(true);
    try {
      const [depts, specs, docs, stats] = await Promise.all([
        hospitalApi.getDepartments(),
        hospitalApi.getSpecializations(),
        hospitalApi.getDoctors(),
        hospitalApi.getAnalytics(),
      ]);
      setDepartments(depts);
      setSpecializations(specs);
      setDoctors(docs);
      setAnalytics(stats);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAll();
  }, []);

  const openDeptModal = (dept?: Department) => {
    setModalKind("dept");
    setEditingDept(dept ?? null);
    setEditingSpec(null);
    setNameInput(dept?.department_name ?? "");
    setDescInput(dept?.description ?? "");
    setError(null);
    dialogRef.current?.showModal();
  };

  const openSpecModal = (spec?: Specialization) => {
    setModalKind("spec");
    setEditingSpec(spec ?? null);
    setEditingDept(null);
    setNameInput(spec?.specialization_name ?? "");
    setDescInput(spec?.description ?? "");
    setDeptIdInput(spec?.department_id ?? (departments[0]?.department_id ?? ""));
    setError(null);
    dialogRef.current?.showModal();
  };

  const closeModal = () => {
    if (dialogRef.current) {
      dialogRef.current.returnValue = "";
      dialogRef.current.close();
    }
    setModalKind(null);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      if (modalKind === "dept") {
        if (editingDept) {
          const res = await hospitalApi.updateDepartment(editingDept.department_id, {
            department_name: nameInput,
            description: descInput,
          });
          setNotice(res.message ?? "Department updated.");
        } else {
          const res = await hospitalApi.createDepartment({
            department_name: nameInput,
            description: descInput,
          });
          setNotice(res.message ?? "Department added.");
        }
      } else if (modalKind === "spec") {
        if (editingSpec) {
          const res = await hospitalApi.updateSpecialization(editingSpec.specialization_id, {
            specialization_name: nameInput,
            department_id: deptIdInput || null,
            description: descInput,
          });
          setNotice(res.message ?? "Specialization updated.");
        } else {
          const res = await hospitalApi.createSpecialization({
            specialization_name: nameInput,
            department_id: deptIdInput || null,
            description: descInput,
          });
          setNotice(res.message ?? "Specialization added.");
        }
      }
      closeModal();
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Operation failed");
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteDept = async (dept: Department) => {
    setError(null);
    try {
      const res = await hospitalApi.deleteDepartment(dept.department_id);
      setNotice(res.message ?? `Deleted ${dept.department_name}`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  };

  const handleDeleteSpec = async (sp: Specialization) => {
    setError(null);
    try {
      const res = await hospitalApi.deleteSpecialization(sp.specialization_id);
      setNotice(res.message ?? `Deleted ${sp.specialization_name}`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  };

  if (loading) {
    return (
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {[1, 2, 3, 4].map((i) => (
          <div key={i} className="surface-card h-44 animate-pulse rounded-2xl" />
        ))}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <EditorialPageHeader
        kicker="/ 06 — HOSPITAL STRUCTURE"
        title="Departments & Specialties"
        meta={`${departments.length} DEPARTMENTS • ${specializations.length} SPECIALIZATIONS`}
      />
      {/* Header Toolbar */}
      <div className="surface-card flex flex-wrap items-center justify-between gap-3 rounded-2xl p-4">
        <div>
          <h2 className="font-display text-base font-semibold">
            Departments &amp; Clinical Specializations
          </h2>
          <p className="text-xs text-[var(--text-muted)]">
            {isStaff
              ? "Admin mode active — add, edit, or delete departments and specializations."
              : "Viewing public hospital departments. Sign in as Staff to manage records."}
          </p>
        </div>
        {isStaff ? (
          <div className="flex flex-wrap gap-2">
            <motion.button
              whileHover={{ scale: 1.03 }}
              whileTap={{ scale: 0.97 }}
              type="button"
              onClick={() => openDeptModal()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-[var(--accent)] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[var(--accent-hover)]"
            >
              <Plus className="h-3.5 w-3.5" />
              Add Department
            </motion.button>
            <motion.button
              whileHover={{ scale: 1.03 }}
              whileTap={{ scale: 0.97 }}
              type="button"
              onClick={() => openSpecModal()}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3.5 py-2 text-xs font-semibold hover:border-[var(--accent)]"
            >
              <Plus className="h-3.5 w-3.5 text-[var(--accent)]" />
              Add Specialization
            </motion.button>
          </div>
        ) : (
          <button
            type="button"
            onClick={openAuthModal}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--border-subtle)] px-3 py-2 text-xs font-medium text-[var(--accent-text)] hover:bg-[var(--bg-elevated)]"
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            Staff Admin Sign In
          </button>
        )}
      </div>

      {notice && (
        <div className="flex items-center justify-between rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-700 dark:text-emerald-300">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice(null)} aria-label="Dismiss">
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {error && !modalKind && (
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-600 dark:text-rose-400">
          {error}
        </div>
      )}

      {/* Departments Grid */}
      <motion.div
        variants={staggerContainer}
        initial="hidden"
        animate="show"
        className="grid grid-cols-1 gap-5 md:grid-cols-2"
      >
        {departments.map((dept) => {
          const deptDocs = doctors.filter((d) => d.department_id === dept.department_id);
          const deptStats = analytics?.department_report.find(
            (r) => r.department_id === dept.department_id
          );
          return (
            <KineticCard key={dept.department_id} className="rounded-2xl p-5">
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[var(--accent-soft)] text-[var(--accent-text)]">
                    <Building2 className="h-5 w-5" />
                  </div>
                  <div>
                    <h3 className="font-display text-base font-semibold">{dept.department_name}</h3>
                    <p className="text-xs text-[var(--text-muted)]">{dept.description ?? "—"}</p>
                  </div>
                </div>
                <div className="flex items-center gap-1.5">
                  <span className="font-mono-id rounded bg-[var(--bg-elevated)] px-2 py-0.5 text-[11px] text-[var(--text-muted)]">
                    {dept.department_id}
                  </span>
                  {isStaff && (
                    <>
                      <button
                        type="button"
                        aria-label={`Edit ${dept.department_name}`}
                        onClick={() => openDeptModal(dept)}
                        className="rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-elevated)] hover:text-[var(--text-primary)]"
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        aria-label={`Delete ${dept.department_name}`}
                        onClick={() => void handleDeleteDept(dept)}
                        className="rounded-lg p-1.5 text-rose-500 hover:bg-rose-500/10"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </>
                  )}
                </div>
              </div>

              <div className="mt-4 grid grid-cols-2 gap-3 rounded-xl bg-[var(--bg-elevated)] p-3 text-xs">
                <div>
                  <div className="text-[var(--text-muted)]">Assigned Doctors</div>
                  <div className="font-display mt-0.5 text-lg font-bold">{dept.doctor_count}</div>
                </div>
                <div>
                  <div className="text-[var(--text-muted)]">Appointments</div>
                  <div className="font-display mt-0.5 text-lg font-bold">
                    {deptStats?.appointment_count ?? 0}
                  </div>
                </div>
              </div>

              <div className="mt-4 space-y-2">
                {deptDocs.length === 0 ? (
                  <div className="text-xs text-[var(--text-muted)]">No doctors assigned yet.</div>
                ) : (
                  deptDocs.map((doc) => (
                    <div
                      key={doc.doctor_id}
                      className="flex items-center justify-between rounded-xl border border-[var(--border-subtle)] px-3 py-2 text-xs"
                    >
                      <span className="flex items-center gap-2 font-medium">
                        <Stethoscope className="h-3.5 w-3.5 text-[var(--accent)]" />
                        {doc.doctor_name}
                        <span className="text-[var(--text-muted)]">({doc.qualification})</span>
                      </span>
                      <span className="font-semibold">₹{doc.consultation_fee}</span>
                    </div>
                  ))
                )}
              </div>
            </KineticCard>
          );
        })}
      </motion.div>

      {/* Specializations Catalog */}
      <section className="surface-card rounded-2xl p-5">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Award className="h-4 w-4 text-[var(--accent)]" />
            <h3 className="font-display text-base font-semibold">
              Specializations Catalog ({specializations.length})
            </h3>
          </div>
          {isStaff && (
            <button
              type="button"
              onClick={() => openSpecModal()}
              className="text-xs font-semibold text-[var(--accent-text)] hover:underline"
            >
              + New Specialization
            </button>
          )}
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {specializations.map((sp) => (
            <motion.div
              key={sp.specialization_id}
              layout
              whileHover={{ y: -2 }}
              className="flex items-start justify-between gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3.5 text-xs"
            >
              <div>
                <div className="font-semibold text-[var(--text-primary)]">
                  {sp.specialization_name}
                </div>
                <div className="mt-0.5 text-[var(--text-muted)]">
                  {sp.department_name ?? "General"} · {sp.doctor_count} doctor(s)
                </div>
              </div>
              {isStaff && (
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    aria-label={`Edit ${sp.specialization_name}`}
                    onClick={() => openSpecModal(sp)}
                    className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--bg-surface)] hover:text-[var(--text-primary)]"
                  >
                    <Pencil className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    aria-label={`Delete ${sp.specialization_name}`}
                    onClick={() => void handleDeleteSpec(sp)}
                    className="rounded p-1 text-rose-500 hover:bg-rose-500/10"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}
            </motion.div>
          ))}
        </div>
      </section>

      {/* Native <dialog> Modal for Department / Specialization Add & Edit */}
      <dialog ref={dialogRef} aria-labelledby={titleId} onClose={closeModal}>
        <div className="p-6">
          <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
            <h2 id={titleId} className="font-display text-lg font-semibold">
              {modalKind === "dept"
                ? editingDept
                  ? "Edit Department"
                  : "Add Department"
                : editingSpec
                ? "Edit Specialization"
                : "Add Specialization"}
            </h2>
            <button type="button" onClick={closeModal} aria-label="Close modal">
              <X className="h-4 w-4 text-[var(--text-muted)]" />
            </button>
          </div>

          <form onSubmit={handleSave} className="mt-4 space-y-4">
            <div>
              <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                {modalKind === "dept" ? "Department Name" : "Specialization Name"}
              </label>
              <input
                type="text"
                required
                autoFocus
                value={nameInput}
                onChange={(e) => setNameInput(e.target.value)}
                placeholder={modalKind === "dept" ? "Enter department name" : "Enter specialization name"}
                className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
              />
            </div>

            {modalKind === "spec" && (
              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                  Department
                </label>
                <select
                  value={deptIdInput}
                  onChange={(e) => setDeptIdInput(e.target.value)}
                  className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
                >
                  <option value="">General / Unassigned</option>
                  {departments.map((d) => (
                    <option key={d.department_id} value={d.department_id}>
                      {d.department_name}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div>
              <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                Description
              </label>
              <input
                type="text"
                value={descInput}
                onChange={(e) => setDescInput(e.target.value)}
                placeholder="Clinical overview..."
                className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm"
              />
            </div>

            {error && (
              <div className="rounded-lg bg-rose-500/10 px-3 py-2 text-xs text-rose-600 dark:text-rose-400">
                {error}
              </div>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={closeModal}
                className="rounded-lg border border-[var(--border-subtle)] px-4 py-2 text-sm font-medium"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-60"
              >
                {saving ? "Saving..." : "Save"}
              </button>
            </div>
          </form>
        </div>
      </dialog>
    </div>
  );
}

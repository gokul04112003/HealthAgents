import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { KeyRound, ShieldCheck, Stethoscope, UserCheck, UserPlus, X } from "lucide-react";
import { useAuth } from "../hooks/useAuth";

export function AuthModal() {
  const { authModalOpen, closeAuthModal, verifyPatient, registerPatient, loginDoctor, loginStaff } =
    useAuth();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  const [mode, setMode] = useState<"patient" | "register" | "doctor" | "staff">("patient");
  const [patientId, setPatientId] = useState("P101");
  const [phone, setPhone] = useState("9876500101");
  const [email, setEmail] = useState("");

  // Registration fields
  const [regName, setRegName] = useState("");
  const [regAge, setRegAge] = useState("");
  const [regGender, setRegGender] = useState("Male");
  const [regPhone, setRegPhone] = useState("");
  const [regEmail, setRegEmail] = useState("");

  // Doctor sign-in fields
  const [doctorId, setDoctorId] = useState("D102");
  const [doctorPhone, setDoctorPhone] = useState("9000000102");

  const [staffPin, setStaffPin] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (authModalOpen && !dialog.open) {
      setError(null);
      dialog.showModal();
    } else if (!authModalOpen && dialog.open) {
      dialog.close();
    }
  }, [authModalOpen]);

  const handleClose = () => {
    const dialog = dialogRef.current;
    if (dialog) dialog.returnValue = "";
    closeAuthModal();
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      if (mode === "patient") {
        await verifyPatient(patientId, phone || undefined, email || undefined);
      } else if (mode === "register") {
        await registerPatient({
          patient_name: regName.trim(),
          age: regAge ? Number(regAge) : null,
          gender: regGender || null,
          phone: regPhone.trim() || null,
          email: regEmail.trim() || null,
        });
      } else if (mode === "doctor") {
        await loginDoctor(doctorId, doctorPhone);
      } else {
        await loginStaff(staffPin);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      onClose={handleClose}
      onCancel={(e) => {
        e.preventDefault();
        handleClose();
      }}
    >
      <div className="p-6">
        <div className="flex items-start justify-between gap-4 border-b border-[var(--border-subtle)] pb-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center bg-[var(--volt)] text-[var(--volt-ink)]">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <h2 id={titleId} className="font-display text-lg font-bold uppercase tracking-tight">
                Verify Identity &amp; Access
              </h2>
              <p className="font-mono-id text-[11px] text-[var(--text-muted)]">
                PATIENT • NEW PATIENT • DOCTOR • STAFF
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleClose}
            aria-label="Close verification dialog"
            className="border border-[var(--border-subtle)] p-1.5 text-[var(--text-muted)] hover:border-[var(--border-strong)] hover:text-[var(--text-primary)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-4 grid grid-cols-4 gap-1 bg-[var(--bg-elevated)] p-1">
          {[
            { id: "patient" as const, label: "Patient", icon: UserCheck },
            { id: "register" as const, label: "New", icon: UserPlus },
            { id: "doctor" as const, label: "Doctor", icon: Stethoscope },
            { id: "staff" as const, label: "Staff", icon: KeyRound },
          ].map((tab) => {
            const Icon = tab.icon;
            const active = mode === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => {
                  setMode(tab.id);
                  setError(null);
                }}
                className={`flex items-center justify-center gap-1.5 px-2 py-2 font-mono-id text-[11px] font-semibold uppercase tracking-wider transition ${
                  active
                    ? "bg-[var(--volt)] text-[var(--volt-ink)]"
                    : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>

        <form onSubmit={handleSubmit} className="mt-4 space-y-4">
          {mode === "patient" ? (
            <>
              <div>
                <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                  Patient ID
                </label>
                <input
                  type="text"
                  required
                  autoFocus
                  value={patientId}
                  onChange={(e) => setPatientId(e.target.value)}
                  placeholder="e.g. P101"
                  className="font-mono-id w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                />
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                    Registered Phone
                  </label>
                  <input
                    type="tel"
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                    placeholder="9876500101"
                    className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                    Or Registered Email
                  </label>
                  <input
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="arun@example.com"
                    className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                  />
                </div>
              </div>
              <p className="text-[11px] text-[var(--text-muted)]">
                Demo patient: <code className="font-mono-id">P101</code> /{" "}
                <code className="font-mono-id">9876500101</code>. New patient? Switch to{" "}
                <button
                  type="button"
                  onClick={() => {
                    setMode("register");
                    setError(null);
                  }}
                  className="font-semibold text-[var(--volt-text)] underline"
                >
                  New
                </button>
                .
              </p>
            </>
          ) : mode === "register" ? (
            <>
              <div>
                <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                  Full Name
                </label>
                <input
                  type="text"
                  required
                  autoFocus
                  value={regName}
                  onChange={(e) => setRegName(e.target.value)}
                  placeholder="e.g. Gokul Raj"
                  className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                    Age
                  </label>
                  <input
                    type="number"
                    min={0}
                    max={130}
                    value={regAge}
                    onChange={(e) => setRegAge(e.target.value)}
                    placeholder="28"
                    className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                    Gender
                  </label>
                  <select
                    value={regGender}
                    onChange={(e) => setRegGender(e.target.value)}
                    className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                  >
                    <option value="Male">Male</option>
                    <option value="Female">Female</option>
                    <option value="Other">Other</option>
                  </select>
                </div>
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                    Phone Number
                  </label>
                  <input
                    type="tel"
                    required
                    value={regPhone}
                    onChange={(e) => setRegPhone(e.target.value)}
                    placeholder="8072750055"
                    className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                    Email Address
                  </label>
                  <input
                    type="email"
                    value={regEmail}
                    onChange={(e) => setRegEmail(e.target.value)}
                    placeholder="name@example.com"
                    className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                  />
                </div>
              </div>
            </>
          ) : mode === "doctor" ? (
            <>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                    Doctor ID
                  </label>
                  <input
                    type="text"
                    required
                    autoFocus
                    value={doctorId}
                    onChange={(e) => setDoctorId(e.target.value)}
                    placeholder="D102"
                    className="font-mono-id w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                    Registered Phone
                  </label>
                  <input
                    type="tel"
                    required
                    value={doctorPhone}
                    onChange={(e) => setDoctorPhone(e.target.value)}
                    placeholder="9000000102"
                    className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                  />
                </div>
              </div>
              <p className="text-[11px] text-[var(--text-muted)]">
                Sign in as a doctor (e.g. <code className="font-mono-id">D102</code> Dr. Priya /{" "}
                <code className="font-mono-id">9000000102</code> or{" "}
                <code className="font-mono-id">D101</code> /{" "}
                <code className="font-mono-id">9000000101</code>) to open &amp; schedule your slots by voice or chat.
              </p>
            </>
          ) : (
            <div>
              <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                Staff Access PIN
              </label>
              <input
                type="password"
                required
                autoFocus
                value={staffPin}
                onChange={(e) => setStaffPin(e.target.value)}
                placeholder="Enter staff access PIN"
                className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
              />
              <p className="mt-1.5 text-xs text-[var(--text-muted)]">
                Configured via <code className="font-mono-id">STAFF_ACCESS_PIN</code> in backend environment.
              </p>
            </div>
          )}

          {error && (
            <div className="border border-rose-500/35 bg-rose-500/10 px-3 py-2 font-mono-id text-xs text-rose-500">
              {error}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={handleClose}
              className="border border-[var(--border-subtle)] px-4 py-2 font-mono-id text-xs uppercase tracking-wider text-[var(--text-secondary)] hover:border-[var(--border-strong)]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="volt-btn px-5 py-2 font-mono-id text-xs font-bold uppercase tracking-wider disabled:opacity-60"
            >
              {loading
                ? "Please wait..."
                : mode === "patient"
                ? "Verify Patient"
                : mode === "register"
                ? "Register & Sign In"
                : mode === "doctor"
                ? "Sign In as Doctor"
                : "Sign In as Staff"}
            </button>
          </div>
        </form>
      </div>
    </dialog>
  );
}

import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { KeyRound, ShieldCheck, Stethoscope, UserCheck, UserPlus, X } from "lucide-react";
import { useAuth } from "../hooks/useAuth";

export function AuthModal() {
  const {
    authModalOpen,
    closeAuthModal,
    verifyPatient,
    registerPatient,
    loginDoctor,
    registerStaff,
    loginStaff,
    resetStaffPassword,
  } = useAuth();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  const [mode, setMode] = useState<"patient" | "register" | "doctor" | "staff">("patient");
  const [staffPanel, setStaffPanel] = useState<"signin" | "register" | "forgot">("signin");
  const [staffLoginMethod, setStaffLoginMethod] = useState<"account" | "pin">("account");
  const [patientId, setPatientId] = useState("P101");
  const [phone, setPhone] = useState("9876500101");
  const [email, setEmail] = useState("");

  // Patient registration fields
  const [regName, setRegName] = useState("");
  const [regAge, setRegAge] = useState("");
  const [regGender, setRegGender] = useState("Male");
  const [regPhone, setRegPhone] = useState("");
  const [regEmail, setRegEmail] = useState("");

  // Doctor sign-in fields
  const [doctorId, setDoctorId] = useState("D102");
  const [doctorPhone, setDoctorPhone] = useState("9000000102");

  // Staff sign-in & registration fields
  const [staffIdentifier, setStaffIdentifier] = useState("");
  const [staffPassword, setStaffPassword] = useState("");
  const [staffPin, setStaffPin] = useState("");
  const [staffRegName, setStaffRegName] = useState("");
  const [staffRegEmail, setStaffRegEmail] = useState("");
  const [staffRegPhone, setStaffRegPhone] = useState("");
  const [staffRegDept, setStaffRegDept] = useState("Administration");
  const [staffRegPassword, setStaffRegPassword] = useState("");
  const [staffInvitePin, setStaffInvitePin] = useState("");
  const [resetIdentifier, setResetIdentifier] = useState("");
  const [resetInvitePin, setResetInvitePin] = useState("");
  const [resetNewPassword, setResetNewPassword] = useState("");
  const [resetConfirmPassword, setResetConfirmPassword] = useState("");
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
      } else if (staffPanel === "forgot") {
        if (resetNewPassword !== resetConfirmPassword) {
          setError("New passwords do not match.");
          setLoading(false);
          return;
        }
        await resetStaffPassword({
          identifier: resetIdentifier.trim(),
          invite_pin: resetInvitePin,
          new_password: resetNewPassword,
        });
      } else if (staffPanel === "register") {
        await registerStaff({
          staff_name: staffRegName.trim(),
          email: staffRegEmail.trim(),
          phone: staffRegPhone.trim() || null,
          department: staffRegDept.trim() || "Administration",
          password: staffRegPassword,
          invite_pin: staffInvitePin,
        });
      } else if (staffLoginMethod === "account") {
        await loginStaff({
          identifier: staffIdentifier.trim(),
          password: staffPassword,
        });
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
                  placeholder="Enter Patient ID"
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
                    placeholder="Enter phone number"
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
                    placeholder="Enter email address"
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
                  placeholder="Enter Your full name"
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
                    placeholder="Age"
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
                    placeholder="Enter your phone number"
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
                    placeholder="Enter your email address"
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
                    placeholder="Enter Doctor ID"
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
                    placeholder="Enter registered phone number"
                    className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                  />
                </div>
              </div>
              <p className="text-[11px] text-[var(--text-muted)]">
                Sign in as a doctor <code className="font-mono-id"></code> {" "}
                <code className="font-mono-id"></code> {" "}
                <code className="font-mono-id"></code> {" "}
                <code className="font-mono-id"></code> to open &amp; schedule your slots by voice or chat.
              </p>
            </>
          ) : (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-1 border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-1">
                <button
                  type="button"
                  onClick={() => {
                    setStaffPanel("signin");
                    setError(null);
                  }}
                  className={`px-3 py-1.5 font-mono-id text-[11px] font-semibold uppercase tracking-wider transition ${
                    staffPanel === "signin"
                      ? "bg-[var(--bg-surface)] text-[var(--volt-text)] border border-[var(--volt-text)]/40"
                      : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  Staff Sign In
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setStaffPanel("register");
                    setError(null);
                  }}
                  className={`px-3 py-1.5 font-mono-id text-[11px] font-semibold uppercase tracking-wider transition ${
                    staffPanel === "register"
                      ? "bg-[var(--bg-surface)] text-[var(--volt-text)] border border-[var(--volt-text)]/40"
                      : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  Register Staff
                </button>
              </div>

              {staffPanel === "signin" ? (
                <>
                  <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-2">
                    <span className="font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-muted)]">
                      Method: {staffLoginMethod === "account" ? "Staff Account" : "Access PIN"}
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        setStaffLoginMethod((prev) => (prev === "account" ? "pin" : "account"));
                        setError(null);
                      }}
                      className="font-mono-id text-[11px] font-semibold text-[var(--volt-text)] underline"
                    >
                      {staffLoginMethod === "account" ? "Use Access PIN instead" : "Use Staff ID / Email instead"}
                    </button>
                  </div>

                  {staffLoginMethod === "account" ? (
                    <div className="space-y-3">
                      <div>
                        <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                          Staff ID or Work Email
                        </label>
                        <input
                          type="text"
                          required
                          autoFocus
                          value={staffIdentifier}
                          onChange={(e) => setStaffIdentifier(e.target.value)}
                          placeholder="Staff ID or Work Email"
                          className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                        />
                      </div>
                      <div>
                        <div className="mb-1 flex items-center justify-between">
                          <label className="block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                            Password
                          </label>
                          <button
                            type="button"
                            onClick={() => {
                              setResetIdentifier(staffIdentifier);
                              setResetInvitePin("");
                              setResetNewPassword("");
                              setResetConfirmPassword("");
                              setStaffPanel("forgot");
                              setError(null);
                            }}
                            className="font-mono-id text-[11px] font-semibold text-[var(--volt-text)] underline"
                          >
                            Forgot password?
                          </button>
                        </div>
                        <input
                          type="password"
                          required
                          minLength={6}
                          value={staffPassword}
                          onChange={(e) => setStaffPassword(e.target.value)}
                          placeholder="Enter staff password"
                          className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                        />
                      </div>
                      <p className="text-[11px] text-[var(--text-muted)]">
                        New staff member? Switch to{" "}
                        <button
                          type="button"
                          onClick={() => {
                            setStaffPanel("register");
                            setError(null);
                          }}
                          className="font-semibold text-[var(--volt-text)] underline"
                        >
                          Register Staff
                        </button>
                        .
                      </p>
                    </div>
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
                </>
              ) : staffPanel === "forgot" ? (
                <div className="space-y-3">
                  <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-2">
                    <span className="font-mono-id text-[11px] uppercase tracking-wider text-[var(--volt-text)]">
                      Reset Staff Password
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        setStaffPanel("signin");
                        setError(null);
                      }}
                      className="font-mono-id text-[11px] font-semibold text-[var(--volt-text)] underline"
                    >
                      Back to Sign In
                    </button>
                  </div>
                  <div>
                    <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                      Staff ID or Work Email
                    </label>
                    <input
                      type="text"
                      required
                      autoFocus
                      value={resetIdentifier}
                      onChange={(e) => setResetIdentifier(e.target.value)}
                      placeholder="e.g. STF101 or staff@hospital.org"
                      className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                      Staff Authorization PIN
                    </label>
                    <input
                      type="password"
                      required
                      value={resetInvitePin}
                      onChange={(e) => setResetInvitePin(e.target.value)}
                      placeholder="Enter hospital STAFF_ACCESS_PIN"
                      className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                    />
                  </div>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div>
                      <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                        New Password
                      </label>
                      <input
                        type="password"
                        required
                        minLength={6}
                        value={resetNewPassword}
                        onChange={(e) => setResetNewPassword(e.target.value)}
                        placeholder="Min 6 characters"
                        className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                        Confirm Password
                      </label>
                      <input
                        type="password"
                        required
                        minLength={6}
                        value={resetConfirmPassword}
                        onChange={(e) => setResetConfirmPassword(e.target.value)}
                        placeholder="Repeat new password"
                        className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                      />
                    </div>
                  </div>
                </div>
              ) : (
                <div className="space-y-3">
                  <div>
                    <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                      Staff Full Name
                    </label>
                    <input
                      type="text"
                      required
                      autoFocus
                      value={staffRegName}
                      onChange={(e) => setStaffRegName(e.target.value)}
                      placeholder="Enter staff full name"
                      className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                    />
                  </div>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div>
                      <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                        Work Email
                      </label>
                      <input
                        type="email"
                        required
                        value={staffRegEmail}
                        onChange={(e) => setStaffRegEmail(e.target.value)}
                        placeholder="Enter work email"
                        className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                        Phone Number
                      </label>
                      <input
                        type="tel"
                        value={staffRegPhone}
                        onChange={(e) => setStaffRegPhone(e.target.value)}
                        placeholder="Enter phone number"
                        className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                      />
                    </div>
                  </div>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div>
                      <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                        Department / Unit
                      </label>
                      <select
                        value={staffRegDept}
                        onChange={(e) => setStaffRegDept(e.target.value)}
                        className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                      >
                        <option value="Administration">Administration</option>
                        <option value="Reception">Reception</option>
                        <option value="Operations">Operations</option>
                        <option value="Clinical Support">Clinical Support</option>
                        <option value="Billing">Billing</option>
                      </select>
                    </div>
                    <div>
                      <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                        Password
                      </label>
                      <input
                        type="password"
                        required
                        minLength={6}
                        value={staffRegPassword}
                        onChange={(e) => setStaffRegPassword(e.target.value)}
                        placeholder="Min 6 characters"
                        className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="mb-1 block font-mono-id text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                      Staff Authorization PIN
                    </label>
                    <input
                      type="password"
                      required
                      value={staffInvitePin}
                      onChange={(e) => setStaffInvitePin(e.target.value)}
                      placeholder="Enter hospital STAFF_ACCESS_PIN to authorize"
                      className="w-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm outline-none focus:border-[var(--volt-text)]"
                    />
                  </div>
                </div>
              )}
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
                : staffPanel === "register"
                ? "Register & Sign In"
                : staffPanel === "forgot"
                ? "Reset Password & Sign In"
                : "Sign In as Staff"}
            </button>
          </div>
        </form>
      </div>
    </dialog>
  );
}

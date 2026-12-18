import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { hospitalApi } from "../services/api";
import type { AuthSession } from "../types/hospital";

interface AuthContextValue {
  session: AuthSession | null;
  authModalOpen: boolean;
  openAuthModal: () => void;
  closeAuthModal: () => void;
  verifyPatient: (patientId: string, phone?: string, email?: string) => Promise<void>;
  registerPatient: (payload: {
    patient_name: string;
    age?: number | null;
    gender?: string | null;
    phone?: string | null;
    email?: string | null;
  }) => Promise<AuthSession>;
  loginDoctor: (doctorId: string, phone: string) => Promise<void>;
  loginStaff: (pin: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function loadStoredAuth(): AuthSession | null {
  try {
    const raw = localStorage.getItem("medflow_auth");
    if (!raw) return null;
    const parsed = JSON.parse(raw) as AuthSession;
    if (parsed.expires_at * 1000 < Date.now()) {
      localStorage.removeItem("medflow_auth");
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<AuthSession | null>(loadStoredAuth);
  const [authModalOpen, setAuthModalOpen] = useState(false);

  useEffect(() => {
    if (!session) return;
    const msLeft = session.expires_at * 1000 - Date.now();
    if (msLeft <= 0) {
      setSession(null);
      localStorage.removeItem("medflow_auth");
      return;
    }
    const timer = window.setTimeout(() => {
      setSession(null);
      localStorage.removeItem("medflow_auth");
    }, msLeft);
    return () => window.clearTimeout(timer);
  }, [session]);

  const persistSession = (next: AuthSession) => {
    setSession(next);
    localStorage.setItem("medflow_auth", JSON.stringify(next));
    setAuthModalOpen(false);
  };

  const verifyPatient = async (patientId: string, phone?: string, email?: string) => {
    const res = await hospitalApi.verifyPatient(patientId.trim().toUpperCase(), phone, email);
    persistSession(res);
  };

  const registerPatient = async (payload: {
    patient_name: string;
    age?: number | null;
    gender?: string | null;
    phone?: string | null;
    email?: string | null;
  }) => {
    const res = await hospitalApi.registerPatient(payload);
    persistSession(res);
    return res;
  };

  const loginDoctor = async (doctorId: string, phone: string) => {
    const res = await hospitalApi.doctorLogin(doctorId.trim().toUpperCase(), phone.trim());
    persistSession(res);
  };

  const loginStaff = async (pin: string) => {
    const res = await hospitalApi.staffLogin(pin);
    persistSession(res);
  };

  const logout = () => {
    setSession(null);
    localStorage.removeItem("medflow_auth");
  };

  return (
    <AuthContext.Provider
      value={{
        session,
        authModalOpen,
        openAuthModal: () => setAuthModalOpen(true),
        closeAuthModal: () => setAuthModalOpen(false),
        verifyPatient,
        registerPatient,
        loginDoctor,
        loginStaff,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}

import type {
  ActivityEvent,
  AnalyticsData,
  Appointment,
  AuthSession,
  AvailableDoctorGroup,
  ChatTurnResult,
  Department,
  Doctor,
  HealthStatus,
  Patient,
  ScheduleSlot,
  ScopedWhatsAppNotification,
  Specialization,
  WhatsAppMonitoringData,
  WhatsAppNotificationItem,
  WhatsAppSummary,
} from "../types/hospital";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "";

function getStoredToken(): string | null {
  try {
    const raw = localStorage.getItem("medflow_auth");
    if (!raw) return null;
    const parsed = JSON.parse(raw) as AuthSession;
    if (parsed.expires_at * 1000 < Date.now()) {
      localStorage.removeItem("medflow_auth");
      return null;
    }
    return parsed.access_token;
  } catch {
    return null;
  }
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init?.headers ?? {});
  if (!headers.has("Content-Type") && init?.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  const payload = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = payload?.detail;
    const msg =
      typeof detail === "string"
        ? detail
        : detail?.message ??
          (res.status >= 500 && !payload
            ? "Backend API server unreachable (HTTP 500). Start FastAPI on port 8000 (or run .\\start_app.ps1)."
            : `Request failed (${res.status})`);
    throw new Error(msg);
  }
  return (payload ?? {}) as T;
}

export const hospitalApi = {
  getHealth: () => apiFetch<HealthStatus>("/api/health"),

  getVoiceStatus: () =>
    apiFetch<{
      gemini_live_configured: boolean;
      model: string;
      input_audio_format: string;
      output_audio_format: string;
      preset_voices: string[];
      browser_speech_fallback: boolean;
    }>("/api/voice/status"),

  verifyPatient: (patient_id: string, phone?: string, email?: string) =>
    apiFetch<AuthSession>("/api/auth/patient/verify", {
      method: "POST",
      body: JSON.stringify({ patient_id, phone: phone || null, email: email || null }),
    }),

  registerPatient: (body: {
    patient_name: string;
    age?: number | null;
    gender?: string | null;
    phone?: string | null;
    email?: string | null;
  }) =>
    apiFetch<AuthSession>("/api/auth/patient/register", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  doctorLogin: (doctor_id: string, phone: string) =>
    apiFetch<AuthSession>("/api/auth/doctor", {
      method: "POST",
      body: JSON.stringify({ doctor_id, phone }),
    }),

  staffRegister: (body: {
    staff_name: string;
    email: string;
    phone?: string | null;
    department?: string | null;
    password: string;
    invite_pin: string;
  }) =>
    apiFetch<AuthSession>("/api/auth/staff/register", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  staffLogin: (
    payload: string | { access_pin?: string; identifier?: string; password?: string }
  ) =>
    apiFetch<AuthSession>("/api/auth/staff", {
      method: "POST",
      body: JSON.stringify(typeof payload === "string" ? { access_pin: payload } : payload),
    }),

  staffResetPassword: (body: {
    identifier: string;
    invite_pin: string;
    new_password: string;
  }) =>
    apiFetch<AuthSession>("/api/auth/staff/reset-password", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  getDoctors: async (params?: {
    query?: string;
    specialization?: string;
    department?: string;
    max_fee?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.query) qs.set("query", params.query);
    if (params?.specialization) qs.set("specialization", params.specialization);
    if (params?.department) qs.set("department", params.department);
    if (params?.max_fee !== undefined) qs.set("max_fee", String(params.max_fee));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    const res = await apiFetch<{ data: Doctor[] }>(`/api/doctors${suffix}`);
    return res.data;
  },

  getDoctorDetails: async (doctorId: string) => {
    const res = await apiFetch<{ data: Doctor }>(`/api/doctors/${doctorId}`);
    return res.data;
  },

  getDoctorSchedule: async (doctorId: string, scheduleDate?: string) => {
    const qs = scheduleDate ? `?schedule_date=${encodeURIComponent(scheduleDate)}` : "";
    const res = await apiFetch<{ data: ScheduleSlot[] }>(`/api/schedules/${doctorId}${qs}`);
    return res.data;
  },

  getAvailableSlots: async (params?: {
    doctor_id?: string;
    department?: string;
    schedule_date?: string;
    include_past?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (params?.doctor_id) qs.set("doctor_id", params.doctor_id);
    if (params?.department) qs.set("department", params.department);
    if (params?.schedule_date) qs.set("schedule_date", params.schedule_date);
    if (params?.include_past) qs.set("include_past", "true");
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    const res = await apiFetch<{ data: ScheduleSlot[] }>(`/api/availability/slots${suffix}`);
    return res.data;
  },

  getAvailableDoctors: async (scheduleDate: string, includePast = false) => {
    const qs = new URLSearchParams({ schedule_date: scheduleDate });
    if (includePast) qs.set("include_past", "true");
    const res = await apiFetch<{ data: AvailableDoctorGroup[] }>(
      `/api/availability/doctors?${qs.toString()}`
    );
    return res.data;
  },

  getDepartments: async (query?: string) => {
    const qs = query ? `?query=${encodeURIComponent(query)}` : "";
    const res = await apiFetch<{ data: Department[] }>(`/api/departments${qs}`);
    return res.data;
  },

  getSpecializations: async () => {
    const res = await apiFetch<{ data: Specialization[] }>("/api/specializations");
    return res.data;
  },

  createDepartment: (body: { department_name: string; description?: string | null }) =>
    apiFetch<{ data: Department; message?: string }>("/api/admin/departments", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateDepartment: (
    departmentId: string,
    body: { department_name?: string; description?: string | null }
  ) =>
    apiFetch<{ data: Department; message?: string }>(`/api/admin/departments/${departmentId}`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),

  deleteDepartment: (departmentId: string) =>
    apiFetch<{ message?: string }>(`/api/admin/departments/${departmentId}`, {
      method: "DELETE",
    }),

  createSpecialization: (body: {
    specialization_name: string;
    department_id?: string | null;
    description?: string | null;
  }) =>
    apiFetch<{ data: Specialization; message?: string }>("/api/admin/specializations", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateSpecialization: (
    specializationId: string,
    body: {
      specialization_name?: string;
      department_id?: string | null;
      description?: string | null;
    }
  ) =>
    apiFetch<{ message?: string }>(`/api/admin/specializations/${specializationId}`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),

  deleteSpecialization: (specializationId: string) =>
    apiFetch<{ message?: string }>(`/api/admin/specializations/${specializationId}`, {
      method: "DELETE",
    }),

  createDoctor: (body: {
    doctor_name: string;
    specialization: string;
    department_id?: string | null;
    qualification?: string | null;
    consultation_fee?: number | null;
    phone?: string | null;
  }) =>
    apiFetch<{ data: Doctor; message?: string }>("/api/admin/doctors", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updateDoctor: (
    doctorId: string,
    body: {
      doctor_name?: string;
      specialization?: string;
      department_id?: string | null;
      qualification?: string | null;
      consultation_fee?: number | null;
      phone?: string | null;
    }
  ) =>
    apiFetch<{ data: Doctor; message?: string }>(`/api/admin/doctors/${doctorId}`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),

  deleteDoctor: (doctorId: string) =>
    apiFetch<{ message?: string }>(`/api/admin/doctors/${doctorId}`, {
      method: "DELETE",
    }),

  createScheduleSlot: (body: {
    doctor_id: string;
    schedule_date: string;
    start_time: string;
    end_time: string;
    availability_status?: "Available" | "Blocked";
  }) =>
    apiFetch<{ data: ScheduleSlot; message?: string }>("/api/admin/schedules", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  createBulkScheduleSlots: (body: {
    doctor_id: string;
    start_date: string;
    end_date: string;
    time_windows?: string[][];
  }) =>
    apiFetch<{ data: { created: ScheduleSlot[]; skipped: string[] }; message?: string }>(
      "/api/admin/schedules/bulk",
      {
        method: "POST",
        body: JSON.stringify(body),
      }
    ),

  updateScheduleSlot: (
    scheduleId: string,
    body: { start_time?: string; end_time?: string; availability_status?: "Available" | "Blocked" }
  ) =>
    apiFetch<{ data: ScheduleSlot; message?: string }>(`/api/admin/schedules/${scheduleId}`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),

  deleteScheduleSlot: (scheduleId: string) =>
    apiFetch<{ message?: string }>(`/api/admin/schedules/${scheduleId}`, {
      method: "DELETE",
    }),

  getPatients: async (query?: string, statusFilter?: string) => {
    const qs = new URLSearchParams();
    if (query) qs.set("query", query);
    if (statusFilter) qs.set("status", statusFilter);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    const res = await apiFetch<{ data: Patient[] }>(`/api/patients${suffix}`);
    return res.data;
  },

  createPatient: (body: {
    patient_name: string;
    age?: number | null;
    gender?: string | null;
    phone?: string | null;
    email?: string | null;
    whatsapp_number?: string | null;
  }) =>
    apiFetch<{ data: Patient; message?: string }>("/api/patients", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  updatePatient: (
    patientId: string,
    body: {
      patient_name?: string;
      age?: number | null;
      gender?: string | null;
      phone?: string | null;
      email?: string | null;
      whatsapp_number?: string | null;
    }
  ) =>
    apiFetch<{ data: Patient; message?: string }>(`/api/patients/${patientId}`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),

  blockPatient: (patientId: string, reason: string) =>
    apiFetch<{ data: Patient; message?: string }>(`/api/patients/${patientId}/block`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),

  unblockPatient: (patientId: string) =>
    apiFetch<{ data: Patient; message?: string }>(`/api/patients/${patientId}/unblock`, {
      method: "POST",
    }),

  deletePatient: (patientId: string) =>
    apiFetch<{ data: { deleted_mode: "soft" | "hard"; patient_id?: string; patient?: Patient }; message?: string }>(
      `/api/patients/${patientId}`,
      { method: "DELETE" }
    ),

  getPatientProfile: async (patientId: string) => {
    const res = await apiFetch<{ data: Patient }>(`/api/patients/${patientId}`);
    return res.data;
  },

  getPatientAppointments: async (patientId: string) => {
    const res = await apiFetch<{ data: Appointment[] }>(
      `/api/patients/${patientId}/appointments`
    );
    return res.data;
  },

  getAppointments: async (params?: {
    status?: string;
    doctor_id?: string;
    schedule_date?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.doctor_id) qs.set("doctor_id", params.doctor_id);
    if (params?.schedule_date) qs.set("schedule_date", params.schedule_date);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    const res = await apiFetch<{ data: Appointment[] }>(`/api/appointments${suffix}`);
    return res.data;
  },

  bookAppointment: (body: {
    patient_id: string;
    schedule_id: string;
    doctor_id?: string;
    reason?: string;
    confirmed: boolean;
  }) =>
    apiFetch<{
      ok: boolean;
      executed: boolean;
      requires_confirmation: boolean;
      confirmation_details?: Record<string, unknown>;
      message?: string;
      data?: Appointment;
    }>("/api/appointments/book", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  cancelAppointment: (appointmentId: string, body: { reason?: string; confirmed: boolean }) =>
    apiFetch<{
      ok: boolean;
      executed: boolean;
      requires_confirmation: boolean;
      confirmation_details?: Record<string, unknown>;
      message?: string;
      data?: Appointment;
    }>(`/api/appointments/${appointmentId}/cancel`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  rescheduleAppointment: (
    appointmentId: string,
    body: { new_schedule_id: string; reason?: string; confirmed: boolean }
  ) =>
    apiFetch<{
      ok: boolean;
      executed: boolean;
      requires_confirmation: boolean;
      confirmation_details?: Record<string, unknown>;
      message?: string;
      data?: Appointment;
    }>(`/api/appointments/${appointmentId}/reschedule`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  getAnalytics: async () => {
    const res = await apiFetch<{ data: AnalyticsData }>("/api/analytics");
    return res.data;
  },

  getActivity: async (limit = 10) => {
    const res = await apiFetch<{ data: ActivityEvent[] }>(
      `/api/analytics/activity?limit=${limit}`
    );
    return res.data;
  },

  getChatHistory: async (sessionId: string) => {
    return apiFetch<{ session_id: string; messages: any[] }>(
      `/api/chat/history/${encodeURIComponent(sessionId)}`
    );
  },

  clearChatHistory: (sessionId: string) =>
    apiFetch<{ ok: boolean }>(`/api/chat/history/${encodeURIComponent(sessionId)}`, {
      method: "DELETE",
    }),

  streamChat: async (
    message: string,
    sessionId: string,
    handlers: {
      onSession?: (sid: string) => void;
      onAgentStep?: (step: { agent: string; action: string; status: string }) => void;
      onToolCall?: (tc: any) => void;
      onToken?: (text: string) => void;
      onDone?: (result: ChatTurnResult) => void;
    }
  ) => {
    const token = getStoredToken();
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (token) headers["Authorization"] = `Bearer ${token}`;

    const res = await fetch(`${API_BASE}/api/chat/stream`, {
      method: "POST",
      headers,
      body: JSON.stringify({ message, session_id: sessionId }),
    });

    if (!res.ok || !res.body) {
      throw new Error(`Chat stream failed (${res.status})`);
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const frames = buffer.split("\n\n");
      buffer = frames.pop() ?? "";

      for (const frame of frames) {
        if (!frame.trim()) continue;
        let eventName = "message";
        let dataLine = "";
        for (const line of frame.split("\n")) {
          if (line.startsWith("event:")) eventName = line.slice(6).trim();
          else if (line.startsWith("data:")) dataLine += line.slice(5).trim();
        }
        if (!dataLine) continue;
        const parsed = JSON.parse(dataLine);
        if (eventName === "session") handlers.onSession?.(parsed.session_id);
        else if (eventName === "agent_step") handlers.onAgentStep?.(parsed);
        else if (eventName === "tool_call") handlers.onToolCall?.(parsed);
        else if (eventName === "token") handlers.onToken?.(parsed.text);
        else if (eventName === "done") handlers.onDone?.(parsed as ChatTurnResult);
      }
    }
  },

  getWhatsAppSummary: async () => {
    const res = await apiFetch<{ ok: boolean; summary: WhatsAppSummary }>(
      "/api/whatsapp/notifications/summary"
    );
    return res.summary;
  },

  getWhatsAppNotifications: async (params?: {
    recipient_type?: string;
    message_status?: string;
    appointment_id?: string;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.recipient_type) qs.set("recipient_type", params.recipient_type);
    if (params?.message_status) qs.set("message_status", params.message_status);
    if (params?.appointment_id) qs.set("appointment_id", params.appointment_id);
    if (params?.limit !== undefined) qs.set("limit", String(params.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    const res = await apiFetch<{ ok: boolean; data: WhatsAppMonitoringData }>(
      `/api/whatsapp/notifications${suffix}`
    );
    return res.data;
  },

  getMyWhatsAppNotifications: async () => {
    const res = await apiFetch<{ ok: boolean; data: ScopedWhatsAppNotification[] }>(
      "/api/whatsapp/my-notifications"
    );
    return res.data;
  },

  retryWhatsAppNotification: async (notificationId: string) => {
    const res = await apiFetch<{ ok: boolean; data: WhatsAppNotificationItem; message?: string }>(
      `/api/whatsapp/notifications/${encodeURIComponent(notificationId)}/retry`,
      { method: "POST" }
    );
    return res;
  },

  getDatabaseTables: async () => {
    const res = await apiFetch<{
      ok: boolean;
      data: {
        table_name: string;
        row_count: number;
        columns: { name: string; type: string; pk: boolean }[];
      }[];
    }>("/api/admin/database/tables");
    return res.data;
  },

  getDatabaseTableRows: async (tableName: string, limit = 100, offset = 0) => {
    const res = await apiFetch<{
      ok: boolean;
      data: {
        table_name: string;
        columns: string[];
        total_rows: number;
        limit: number;
        offset: number;
        rows: Record<string, unknown>[];
      };
    }>(
      `/api/admin/database/tables/${encodeURIComponent(tableName)}?limit=${limit}&offset=${offset}`
    );
    return res.data;
  },
};

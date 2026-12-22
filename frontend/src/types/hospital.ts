export interface ApiErrorDetail {
  code: string;
  message: string;
  details?: Record<string, unknown>;
}

export interface Doctor {
  doctor_id: string;
  doctor_name: string;
  specialization: string;
  department_id: string | null;
  department_name: string | null;
  department_description?: string | null;
  qualification: string | null;
  consultation_fee: number | null;
  phone: string | null;
  available_slots_count?: number;
}

export interface Department {
  department_id: string;
  department_name: string;
  description: string | null;
  doctor_count: number;
}

export interface Specialization {
  specialization_id: string;
  specialization_name: string;
  department_id: string | null;
  department_name: string | null;
  description: string | null;
  doctor_count: number;
}

export interface ScheduleSlot {
  schedule_id: string;
  doctor_id: string;
  doctor_name: string | null;
  specialization: string | null;
  department_id: string | null;
  department_name: string | null;
  schedule_date: string;
  start_time: string;
  end_time: string;
  availability_status: string;
}

export interface AvailableDoctorGroup {
  doctor_id: string;
  doctor_name: string;
  specialization: string;
  department_id: string | null;
  department_name: string | null;
  earliest_slot: {
    schedule_id: string;
    start_time: string;
    end_time: string;
  };
  available_slots: {
    schedule_id: string;
    start_time: string;
    end_time: string;
  }[];
}

export interface Patient {
  patient_id: string;
  patient_name: string;
  age: number | null;
  gender: string | null;
  phone: string | null;
  email: string | null;
  whatsapp_number?: string | null;
  status?: "Active" | "Blocked" | "Deleted";
  block_reason?: string | null;
  blocked_at?: string | null;
  blocked_by?: string | null;
  deleted_at?: string | null;
  created_at?: string | null;
  appointment_count?: number;
}

export interface Appointment {
  appointment_id: string;
  patient_id: string;
  patient_name?: string | null;
  doctor_id: string;
  doctor_name: string | null;
  specialization: string | null;
  department_name: string | null;
  schedule_id: string;
  schedule_date: string | null;
  start_time: string | null;
  end_time: string | null;
  reason: string | null;
  appointment_status: string | null;
  created_at: string | null;
}

export interface AnalyticsData {
  filters: { schedule_date: string | null; month: string | null };
  summary: {
    total_departments: number;
    total_doctors: number;
    total_patients?: number;
    today_date?: string;
    today_appointments?: number;
    total_appointments: number;
    appointments_by_status: Record<string, number>;
    total_schedule_slots: number;
    available_schedule_slots: number;
    booked_schedule_slots: number;
  };
  daily_breakdown: {
    date: string;
    total_appointments: number;
    booked: number;
    cancelled: number;
  }[];
  monthly_breakdown: {
    month: string;
    total_appointments: number;
    booked: number;
    cancelled: number;
  }[];
  doctor_availability: {
    doctor_id: string;
    doctor_name: string;
    specialization: string;
    total_slots: number;
    available_slots: number;
    booked_slots: number;
  }[];
  department_report: {
    department_id: string;
    department_name: string;
    doctor_count: number;
    appointment_count: number;
  }[];
}

export interface ActivityEvent {
  audit_id: number;
  event_type: string;
  entity_type: string;
  entity_id: string;
  actor_type: string;
  details: string | null;
  created_at: string;
}

export interface HealthStatus {
  status: string;
  app_name: string;
  database_connected: boolean;
  hospital_timezone: string;
  ai_models: {
    primary_provider: string;
    primary_model: string;
    primary_configured: boolean;
    fallback_provider: string;
    fallback_model: string;
    fallback_configured: boolean;
  };
  langsmith_tracing: boolean;
  whatsapp?: {
    enabled: boolean;
    api_version: string;
    phone_number_id_configured: boolean;
    business_account_id_configured: boolean;
    access_token_configured: boolean;
  };
}

export interface AuthSession {
  access_token: string;
  role: "patient" | "doctor" | "staff";
  patient_id: string | null;
  patient_name: string | null;
  doctor_id?: string | null;
  doctor_name?: string | null;
  staff_id?: string | null;
  staff_name?: string | null;
  expires_at: number;
}

export interface AgentStep {
  agent: string;
  action: string;
  status: string;
}

export interface ToolCallTrace {
  tool: string;
  args: Record<string, unknown>;
  ok: boolean;
  count?: number | null;
  requires_confirmation?: boolean;
  error_code?: string | null;
}

export interface ChatTurnResult {
  session_id: string;
  route: string;
  response: string;
  llm_provider: string;
  verified_patient_id: string | null;
  requires_confirmation: boolean;
  pending_confirmation: Record<string, unknown> | null;
  execution_trace: AgentStep[];
  tool_calls: ToolCallTrace[];
  structured_data: {
    doctors?: Doctor[];
    slots?: ScheduleSlot[];
    departments?: Department[];
    appointments?: Appointment[];
  };
}

export interface WhatsAppStatusCounts {
  sent: number;
  delivered: number;
  read: number;
  failed: number;
  pending: number;
}

export interface WhatsAppSummary {
  patient: WhatsAppStatusCounts;
  doctor: WhatsAppStatusCounts;
}

export interface WhatsAppNotificationItem {
  notification_id: string;
  appointment_id: string;
  recipient_type: "patient" | "doctor";
  recipient_id: string;
  whatsapp_number: string;
  notification_type: string;
  message_status: "pending" | "sent" | "delivered" | "read" | "failed";
  meta_message_id: string | null;
  error_message: string | null;
  template_name: string | null;
  retry_count: number;
  created_at: string;
  updated_at: string;
}

export interface ScopedWhatsAppNotification {
  notification_id: string;
  appointment_id: string;
  recipient_type: "patient" | "doctor";
  notification_type: string;
  message_status: "pending" | "sent" | "delivered" | "read" | "failed";
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface WhatsAppMonitoringData {
  summary: WhatsAppSummary;
  notifications: WhatsAppNotificationItem[];
}

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:8000";

const TOKEN_KEY = "nm_health_access_token";
const ADMIN_TOKEN_KEY = "nm_health_admin_token";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) window.localStorage.setItem(TOKEN_KEY, token);
  else window.localStorage.removeItem(TOKEN_KEY);
}

export function getStoredAdminToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(ADMIN_TOKEN_KEY);
}

export function setStoredAdminToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) window.localStorage.setItem(ADMIN_TOKEN_KEY, token);
  else window.localStorage.removeItem(ADMIN_TOKEN_KEY);
}

export function withAuthUrl(path: string): string {
  const token = getStoredToken();
  const sep = path.includes("?") ? "&" : "?";
  return token ? `${API_BASE}${path}${sep}access_token=${encodeURIComponent(token)}` : `${API_BASE}${path}`;
}

export interface AuthUser {
  id: string;
  clinic_id: string;
  clinic_name: string;
  full_name: string;
  email: string;
  role: string;
  specialty?: string | null;
  crm?: string | null;
  mfa_enabled: boolean;
  is_super_admin: boolean;
  is_owner: boolean;
  can_prescribe: boolean;
  can_edit_exams: boolean;
  can_manage_clinic: boolean;
  can_view_all_doctors: boolean;
}

export interface ClinicBillingSummary {
  plan_tier: string;
  plan_label: string;
  plan_description: string;
  base_price_brl: number;
  included_doctors: number;
  extra_doctor_price_brl: number;
  active_doctors_count: number;
  extra_doctors_count: number;
  monthly_total_brl: number;
  next_doctor_increment_brl: number;
  next_monthly_total_brl: number;
}

export interface ResetPasswordResult {
  user_id: string;
  full_name: string;
  email: string;
  role: string;
  temporary_password?: string | null;
  mfa_reset: boolean;
  message: string;
}

export interface SuperAdminItem {
  id: string;
  full_name: string;
  email: string;
  active: boolean;
  mfa_enrolled: boolean;
  is_current_user: boolean;
  created_at: string;
}

export interface AdminTeamMember {
  id: string;
  clinic_id: string;
  full_name: string;
  email: string;
  role: string;
  specialty?: string | null;
  crm?: string | null;
  active: boolean;
  clinic_summary?: AdminClinicSummary | null;
}

export interface TeamMemberUpdateBody {
  full_name?: string;
  email?: string;
  specialty?: string;
  crm?: string;
  active?: boolean;
  transfer_patients_to_doctor_id?: string | null;
}

export interface AdminClinicSummary {
  id: string;
  name: string;
  specialty_focus: string;
  plan_tier: string;
  plan_label: string;
  included_doctors: number;
  extra_doctors_count: number;
  unit_extra_doctor_brl: number;
  monthly_total_brl: number;
  whatsapp_phone_display: string;
  whatsapp_phone_number_id?: string | null;
  whatsapp_has_custom_token?: boolean;
  owner_name?: string | null;
  owner_email?: string | null;
  owner_crm?: string | null;
  active: boolean;
  doctors_count: number;
  patients_count: number;
  appointments_count: number;
  created_at: string;
}

export interface LoginChallenge {
  mfa_required: boolean;
  mfa_challenge_token: string;
  user_name: string;
  role: string;
  mfa_enrolled?: boolean;
  otpauth_uri?: string | null;
  dev_totp_hint?: string | null;
}

export interface ClinicContext {
  clinic_id: string;
  clinic_name: string;
  specialty_focus: string;
  whatsapp_phone_display: string;
  doctor_id: string;
  doctor_name: string;
  doctor_crm: string;
  whatsapp_mode: string;
  ai_provider: string;
}

export interface DoctorItem {
  id: string;
  clinic_id: string;
  full_name: string;
  email: string;
  role: string;
  specialty?: string | null;
  crm?: string | null;
  mfa_enabled: boolean;
  active?: boolean;
}

export interface WhatsAppChannelItem {
  id: string;
  clinic_id: string;
  phone_number_id: string;
  display_phone: string;
  default_doctor_id?: string | null;
  default_doctor_name?: string | null;
  active: boolean;
}

export interface PatientSummary {
  id: string;
  full_name: string;
  birth_date: string;
  sex: string;
  cpf_masked: string;
  primary_doctor_id?: string | null;
  primary_doctor_name?: string | null;
  allergies_text?: string | null;
  chronic_conditions_text?: string | null;
  primary_phone?: string | null;
  documents_count: number;
  unreviewed_exams_count: number;
  next_appointment_at?: string | null;
}

export interface SlotItem {
  starts_at: string;
  ends_at: string;
  label: string;
}

export interface DoctorScheduleDay {
  weekday: number;
  weekday_label: string;
  start_time: string;
  end_time: string;
  slot_duration_min: number;
  active: boolean;
}

export interface IntegrationSettings {
  ai_provider: string;
  gemini_model: string;
  gemini_api_key_configured: boolean;
  whatsapp_mode: string;
  meta_phone_number_id: string;
  meta_verify_token: string;
  meta_access_token_configured: boolean;
  meta_app_secret_configured: boolean;
  webhook_url_hint: string;
  suggested_templates: {
    name: string;
    category: string;
    language: string;
    body: string;
  }[];
}

export interface AppointmentItem {
  id: string;
  patient_id: string;
  patient_name: string;
  patient_phone?: string | null;
  doctor_id: string;
  doctor_name: string;
  starts_at: string;
  ends_at: string;
  status: string;
  appointment_type: string;
  source: string;
  notes?: string | null;
  documents_count: number;
  unreviewed_exams_count: number;
}

export interface ExamResultItem {
  id: string;
  document_id: string;
  exam_date: string;
  lab_name: string;
  analyte_raw_name: string;
  analyte_canonical_code: string;
  value_numeric?: number | null;
  value_text: string;
  unit: string;
  ref_raw_text: string;
  flag: string;
  source_page: number;
  confidence_score: number;
  reviewed: boolean;
  reviewed_at?: string | null;
}

export interface PatientDocumentItem {
  id: string;
  patient_id: string;
  source: string;
  file_name: string;
  mime_type: string;
  size_bytes: number;
  page_count: number;
  document_type: string;
  ocr_status: string;
  extracted_summary?: string | null;
  created_at: string;
  preview_url: string;
  exam_results: ExamResultItem[];
}

export interface PrescriptionItemOut {
  id: string;
  medication_name: string;
  dosage: string;
  route: string;
  frequency_text: string;
  schedule_times: string[];
  meal_relation: string;
  duration_days?: number | null;
  friendly_instructions?: string | null;
}

export interface PrescriptionOut {
  id: string;
  encounter_id: string;
  patient_id: string;
  doctor_name: string;
  doctor_crm: string;
  title: string;
  external_provider: string;
  external_prescription_id?: string | null;
  general_instructions?: string | null;
  approved_at: string;
  items: PrescriptionItemOut[];
  secure_link_url?: string | null;
  pdf_url?: string | null;
}

export interface FollowUpItem {
  id: string;
  patient_id: string;
  patient_name: string;
  patient_phone?: string | null;
  target_date: string;
  notify_days_before: number;
  expected_exams_text?: string | null;
  status: string;
  notified_at?: string | null;
}

export interface ExamDeltaItem {
  analyte_canonical_code: string;
  analyte_name: string;
  unit: string;
  previous_value: string;
  previous_date: string;
  latest_value: string;
  latest_date: string;
  delta_text: string;
  direction: "up" | "down" | "stable";
  latest_flag: string;
}

export interface VitalLogItem {
  id: string;
  metric_type: "blood_pressure" | "glucose" | "weight";
  systolic?: number | null;
  diastolic?: number | null;
  value_numeric?: number | null;
  unit: string;
  period: string;
  alert_flag: string;
  raw_message?: string | null;
  recorded_at: string;
}

export interface VitalSummaryItem {
  bp_count: number;
  bp_avg_systolic?: number | null;
  bp_avg_diastolic?: number | null;
  glucose_count: number;
  glucose_avg?: number | null;
  weight_latest?: number | null;
}

export interface PreConsultBriefing {
  exam_deltas: ExamDeltaItem[];
  latest_medications: string[];
  vital_summary: VitalSummaryItem;
  clipboard_text: string;
}

export interface WaitlistItem {
  id: string;
  patient_id: string;
  patient_name: string;
  patient_phone?: string | null;
  preferred_period: string;
  notes?: string | null;
  status: string;
  offered_slot_starts_at?: string | null;
  created_at: string;
}

export interface InboxConversationItem {
  phone_e164: string;
  patient_names: string[];
  active_patient_id?: string | null;
  selected_doctor_id?: string | null;
  selected_doctor_name?: string | null;
  state: string;
  handoff_reason?: string | null;
  last_message_text: string;
  last_message_direction: string;
  last_message_at?: string | null;
  needs_human: boolean;
}

export interface EncounterItem {
  id: string;
  patient_id: string;
  appointment_id?: string | null;
  doctor_id: string;
  doctor_name: string;
  doctor_crm: string;
  chief_complaint?: string | null;
  clinical_notes?: string | null;
  assessment_plan?: string | null;
  patient_orientations?: string | null;
  requested_exams: string[];
  exam_request_indication?: string | null;
  exam_request_pdf_url?: string | null;
  prescription_id?: string | null;
  prescription_pdf_url?: string | null;
  secure_link_url?: string | null;
  status: string;
  started_at: string;
  finished_at?: string | null;
  duration_minutes?: number | null;
  created_at: string;
}

export interface PatientChart {
  patient: PatientSummary;
  appointments: AppointmentItem[];
  encounters: EncounterItem[];
  documents: PatientDocumentItem[];
  exam_timeline: ExamResultItem[];
  prescriptions: PrescriptionOut[];
  follow_ups: FollowUpItem[];
  vital_logs: VitalLogItem[];
  briefing?: PreConsultBriefing | null;
}

export interface ReminderItem {
  id: string;
  appointment_id: string;
  patient_name: string;
  patient_phone?: string | null;
  reminder_type: string;
  scheduled_for: string;
  sent_at?: string | null;
  status: string;
}

export interface AuditLogItem {
  id: string;
  actor_type: string;
  action: string;
  resource_type: string;
  resource_id: string;
  created_at: string;
}

export interface AdminAuditLogItem extends AuditLogItem {
  clinic_id: string;
  clinic_name: string;
}

export interface WhatsAppMessageItem {
  id: string;
  wamid: string;
  phone_e164: string;
  patient_id?: string | null;
  direction: "inbound" | "outbound";
  message_type: string;
  body_text: string;
  attachment_document_id?: string | null;
  quick_replies: string[];
  delivery_status: string;
  created_at: string;
}

export interface SimulatorPhoneGroup {
  phone_e164: string;
  patients: {
    id: string;
    full_name: string;
    birth_date: string;
    relationship_type: string;
  }[];
}

export interface SecureLinkMeta {
  valid: boolean;
  clinic_name: string;
  doctor_name: string;
  patient_first_name: string;
  expires_at: string;
  locked: boolean;
}

export interface SecureLinkPayload {
  clinic_name: string;
  doctor_name: string;
  doctor_crm: string;
  patient_name: string;
  prescription?: PrescriptionOut | null;
  patient_orientations?: string | null;
  requested_exams: string[];
  exam_request_indication?: string | null;
  next_follow_up?: FollowUpItem | null;
  pdf_download_url?: string | null;
  exam_request_pdf_url?: string | null;
}

async function apiFetch<T>(
  path: string,
  init?: RequestInit,
  skipAuth = false,
  useAdminToken = false
): Promise<T> {
  const headers = new Headers(init?.headers || {});
  if (!skipAuth) {
    const token = useAdminToken ? getStoredAdminToken() : getStoredToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
  }
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `Erro HTTP ${res.status}`;
    try {
      const err = await res.json();
      if (err?.detail) detail = err.detail;
    } catch {
      // ignore
    }
    const errObj = new Error(detail) as Error & { status?: number };
    errObj.status = res.status;
    throw errObj;
  }
  return res.json() as Promise<T>;
}

export const api = {
  // Auth + MFA
  login: (email: string, password: string) =>
    apiFetch<LoginChallenge>(
      "/api/auth/login",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      },
      true
    ),
  verifyMfa: (mfa_challenge_token: string, totp_code: string) =>
    apiFetch<{ access_token: string; user: AuthUser }>(
      "/api/auth/verify-mfa",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mfa_challenge_token, totp_code }),
      },
      true
    ),
  forgotPassword: (email: string) =>
    apiFetch<{ message: string; dev_reset_url?: string | null }>(
      "/api/auth/forgot-password",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email }),
      },
      true
    ),
  resetPassword: (reset_token: string, new_password: string) =>
    apiFetch<{ reset: boolean; message: string }>(
      "/api/auth/reset-password",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reset_token, new_password }),
      },
      true
    ),
  getMe: () => apiFetch<AuthUser>("/api/auth/me"),

  // Super Admin Network Machine (/admin)
  adminGetMe: () => apiFetch<AuthUser>("/api/auth/me", undefined, false, true),
  adminListClinics: () => apiFetch<AdminClinicSummary[]>("/api/admin/clinics", undefined, false, true),
  adminCreateClinic: (body: {
    clinic_name: string;
    specialty_focus: string;
    plan_tier: string;
    whatsapp_phone_display: string;
    owner_full_name: string;
    owner_email: string;
    owner_password: string;
    owner_specialty: string;
    owner_crm: string;
  }) =>
    apiFetch<AdminClinicSummary>(
      "/api/admin/clinics",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      false,
      true
    ),
  adminUpdateClinic: (
    clinicId: string,
    body: {
      active?: boolean;
      plan_tier?: string;
      whatsapp_phone_display?: string;
      whatsapp_phone_number_id?: string;
      whatsapp_access_token?: string;
      clear_whatsapp_access_token?: boolean;
    }
  ) =>
    apiFetch<AdminClinicSummary>(
      `/api/admin/clinics/${encodeURIComponent(clinicId)}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      false,
      true
    ),
  adminListClinicTeam: (clinicId: string) =>
    apiFetch<AdminTeamMember[]>(
      `/api/admin/clinics/${encodeURIComponent(clinicId)}/team`,
      undefined,
      false,
      true
    ),
  adminAddClinicTeamMember: (
    clinicId: string,
    body: {
      role: "doctor" | "secretary";
      full_name: string;
      email: string;
      password: string;
      specialty?: string;
      crm?: string;
      dedicated_whatsapp_phone_number_id?: string;
    }
  ) =>
    apiFetch<AdminTeamMember>(
      `/api/admin/clinics/${encodeURIComponent(clinicId)}/team`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      false,
      true
    ),
  adminUpdateClinicTeamMember: (clinicId: string, userId: string, body: TeamMemberUpdateBody) =>
    apiFetch<AdminTeamMember>(
      `/api/admin/clinics/${encodeURIComponent(clinicId)}/team/${encodeURIComponent(userId)}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      false,
      true
    ),
  adminResetTeamPassword: (
    clinicId: string,
    userId: string,
    body: { new_password?: string; reset_mfa?: boolean } = {}
  ) =>
    apiFetch<ResetPasswordResult>(
      `/api/admin/clinics/${encodeURIComponent(clinicId)}/team/${encodeURIComponent(userId)}/reset-password`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      false,
      true
    ),
  adminListSuperAdmins: () => apiFetch<SuperAdminItem[]>("/api/admin/admins", undefined, false, true),
  adminCreateSuperAdmin: (body: { full_name: string; email: string; password: string }) =>
    apiFetch<SuperAdminItem>(
      "/api/admin/admins",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      false,
      true
    ),
  adminUpdateSuperAdminStatus: (userId: string, active: boolean) =>
    apiFetch<SuperAdminItem>(
      `/api/admin/admins/${encodeURIComponent(userId)}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ active }),
      },
      false,
      true
    ),
  adminResetSuperAdminCredentials: (
    userId: string,
    body: { new_password?: string; reset_mfa?: boolean } = {}
  ) =>
    apiFetch<ResetPasswordResult>(
      `/api/admin/admins/${encodeURIComponent(userId)}/reset-password`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      false,
      true
    ),
  adminChangeOwnPassword: (body: { current_password: string; new_password: string }) =>
    apiFetch<{ changed: boolean; message: string }>(
      "/api/admin/me/change-password",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      false,
      true
    ),
  adminGetIntegrationSettings: () =>
    apiFetch<IntegrationSettings>("/api/integrations/settings", undefined, false, true),
  adminUpdateIntegrationSettings: (body: Record<string, unknown>) =>
    apiFetch<IntegrationSettings>(
      "/api/integrations/settings",
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      false,
      true
    ),
  adminListAuditLogs: (clinicId?: string, limit = 50) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (clinicId) params.set("clinic_id", clinicId);
    return apiFetch<AdminAuditLogItem[]>(`/api/admin/audit-logs?${params.toString()}`, undefined, false, true);
  },

  // Clinic, Team & Schedule
  getContext: () => apiFetch<ClinicContext>("/api/context"),
  getBillingSummary: () => apiFetch<ClinicBillingSummary>("/api/billing/summary"),
  getClinicTeam: () => apiFetch<DoctorItem[]>("/api/team"),
  ownerResetMemberPassword: (
    userId: string,
    body: { new_password?: string; reset_mfa?: boolean } = {}
  ) =>
    apiFetch<ResetPasswordResult>(`/api/team/${encodeURIComponent(userId)}/reset-password`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  ownerAddSecretary: (body: { full_name: string; email: string; password: string; specialty?: string }) =>
    apiFetch<DoctorItem>("/api/team/secretaries", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  ownerUpdateTeamMember: (userId: string, body: TeamMemberUpdateBody) =>
    apiFetch<DoctorItem>(`/api/team/${encodeURIComponent(userId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  getDoctors: () => apiFetch<DoctorItem[]>("/api/doctors"),
  addDoctor: (body: {
    full_name: string;
    email: string;
    password: string;
    specialty: string;
    crm: string;
    dedicated_whatsapp_phone_number_id?: string;
    confirm_billing_upgrade?: boolean;
  }) =>
    apiFetch<DoctorItem>("/api/doctors", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  getWhatsAppChannels: () => apiFetch<WhatsAppChannelItem[]>("/api/whatsapp-channels"),
  getSlots: (doctorId?: string) =>
    apiFetch<SlotItem[]>(doctorId ? `/api/slots?doctor_id=${encodeURIComponent(doctorId)}` : "/api/slots"),
  getSchedules: (doctorId?: string) =>
    apiFetch<DoctorScheduleDay[]>(
      doctorId ? `/api/schedules?doctor_id=${encodeURIComponent(doctorId)}` : "/api/schedules"
    ),
  updateSchedules: (days: Omit<DoctorScheduleDay, "weekday_label">[], doctorId?: string) =>
    apiFetch<DoctorScheduleDay[]>(
      doctorId ? `/api/schedules?doctor_id=${encodeURIComponent(doctorId)}` : "/api/schedules",
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(days),
      }
    ),
  getIntegrationSettings: () => apiFetch<IntegrationSettings>("/api/integrations/settings"),
  updateIntegrationSettings: (body: Record<string, unknown>) =>
    apiFetch<IntegrationSettings>("/api/integrations/settings", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),

  // Clinical Consultation Encounters (Start -> SOAP + Meds + Exam Request -> Finalize)
  startEncounter: (body: { patient_id: string; appointment_id?: string; chief_complaint?: string }) =>
    apiFetch<EncounterItem>("/api/encounters/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  finalizeEncounter: (
    encounterId: string,
    body: {
      appointment_id?: string;
      chief_complaint?: string;
      clinical_notes?: string;
      assessment_plan?: string;
      patient_orientations?: string;
      requested_exams: string[];
      exam_request_indication?: string;
      prescription_title?: string;
      external_provider?: string;
      external_prescription_id?: string;
      prescription_items: {
        medication_name: string;
        dosage: string;
        route: string;
        frequency_text: string;
        schedule_times: string[];
        meal_relation: string;
        duration_days?: number | null;
        friendly_instructions?: string;
      }[];
      follow_up_days?: number | null;
      follow_up_exams_text?: string;
      send_whatsapp_link: boolean;
    }
  ) =>
    apiFetch<EncounterItem>(`/api/encounters/${encodeURIComponent(encounterId)}/finalize`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  cancelEncounter: (encounterId: string) =>
    apiFetch<{ cancelled: boolean }>(`/api/encounters/${encodeURIComponent(encounterId)}`, {
      method: "DELETE",
    }),

  // Patients, Exams & Appointments
  getPatients: (doctorId?: string) =>
    apiFetch<PatientSummary[]>(
      doctorId ? `/api/patients?doctor_id=${encodeURIComponent(doctorId)}` : "/api/patients"
    ),
  createPatient: (body: Record<string, unknown>) =>
    apiFetch<PatientSummary>("/api/patients", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  uploadPatientDocument: async (patientId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiFetch<PatientDocumentItem>(`/api/patients/${patientId}/documents`, {
      method: "POST",
      body: form,
    });
  },
  getAppointments: (doctorId?: string) =>
    apiFetch<AppointmentItem[]>(
      doctorId ? `/api/appointments?doctor_id=${encodeURIComponent(doctorId)}` : "/api/appointments"
    ),
  createAppointment: (body: { patient_id: string; starts_at: string; appointment_type: string; notes?: string }) =>
    apiFetch<AppointmentItem>("/api/appointments", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  updateAppointmentStatus: (appointmentId: string, status: string) =>
    apiFetch<{ id: string; status: string; waitlist_offered_count?: number }>(
      `/api/appointments/${appointmentId}/status?status=${encodeURIComponent(status)}`,
      { method: "PATCH" }
    ),
  getWaitlist: () => apiFetch<WaitlistItem[]>("/api/waitlist"),
  addToWaitlist: (body: { patient_id: string; preferred_period?: string; notes?: string }) =>
    apiFetch<WaitlistItem>("/api/waitlist", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  removeFromWaitlist: (entryId: string) =>
    apiFetch<{ deleted: boolean }>(`/api/waitlist/${entryId}`, { method: "DELETE" }),
  getPatientChart: (patientId: string) => apiFetch<PatientChart>(`/api/patients/${patientId}/chart`),
  reviewExam: (examId: string) =>
    apiFetch<ExamResultItem>(`/api/exams/${examId}/review`, { method: "POST" }),
  correctExam: (examId: string, body: { value_text: string; unit?: string; flag?: string }) =>
    apiFetch<ExamResultItem>(`/api/exams/${examId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  createPrescription: (body: unknown) =>
    apiFetch<PrescriptionOut>("/api/prescriptions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),

  // Reminders, Follow-ups, Audit
  getReminders: () => apiFetch<ReminderItem[]>("/api/reminders"),
  dispatchReminders: () =>
    apiFetch<{ sent_count: number }>("/api/reminders/dispatch", { method: "POST" }),
  sendSingleReminder: (reminderId: string) =>
    apiFetch<{ id: string; status: string; wamid: string }>(
      `/api/reminders/${encodeURIComponent(reminderId)}/send`,
      { method: "POST" }
    ),
  getFollowUps: () => apiFetch<FollowUpItem[]>("/api/follow-ups"),
  notifyFollowUp: (id: string) =>
    apiFetch<{ follow_up_id: string; status: string }>(`/api/follow-ups/${id}/notify`, {
      method: "POST",
    }),
  getAuditLogs: () => apiFetch<AuditLogItem[]>("/api/audit-logs"),

  // WhatsApp Simulator
  getWhatsAppPhones: () => apiFetch<SimulatorPhoneGroup[]>("/api/whatsapp/phones"),
  getWhatsAppMessages: (phone: string) =>
    apiFetch<WhatsAppMessageItem[]>(
      `/api/whatsapp/messages?phone_e164=${encodeURIComponent(phone)}`
    ),
  getWhatsAppSession: (phone: string) =>
    apiFetch<{ phone_e164: string; state: string; handoff_reason?: string | null }>(
      `/api/whatsapp/session?phone_e164=${encodeURIComponent(phone)}`
    ),
  sendWhatsAppText: (phone_e164: string, text: string) =>
    apiFetch<WhatsAppMessageItem[]>("/api/whatsapp/simulate/text", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone_e164, text }),
    }),
  sendSyntheticExam: (phone_e164: string, scenario: string) =>
    apiFetch<WhatsAppMessageItem[]>("/api/whatsapp/simulate/synthetic-exam", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone_e164, scenario }),
    }),
  uploadWhatsAppFile: async (phone_e164: string, file: File) => {
    const form = new FormData();
    form.append("phone_e164", phone_e164);
    form.append("file", file);
    form.append("caption", `Exame enviado: ${file.name}`);
    return apiFetch<WhatsAppMessageItem[]>("/api/whatsapp/simulate/upload", {
      method: "POST",
      body: form,
    });
  },
  sendWhatsAppAudioPreset: (phone_e164: string, transcript: string) =>
    apiFetch<WhatsAppMessageItem[]>("/api/whatsapp/simulate/audio-preset", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone_e164, transcript }),
    }),
  uploadWhatsAppAudio: async (phone_e164: string, audioBlob: Blob, fileName = "voz.webm") => {
    const form = new FormData();
    form.append("phone_e164", phone_e164);
    form.append("file", audioBlob, fileName);
    return apiFetch<WhatsAppMessageItem[]>("/api/whatsapp/simulate/audio-upload", {
      method: "POST",
      body: form,
    });
  },

  // Human Handoff Inbox
  getInboxConversations: () => apiFetch<InboxConversationItem[]>("/api/inbox/conversations"),
  replyInboxConversation: (phone_e164: string, text: string) =>
    apiFetch<WhatsAppMessageItem>(`/api/inbox/conversations/${encodeURIComponent(phone_e164)}/reply`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    }),
  resolveInboxHandoff: (phone_e164: string, closing_message?: string) =>
    apiFetch<{ phone_e164: string; state: string }>(
      `/api/inbox/conversations/${encodeURIComponent(phone_e164)}/resolve`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ closing_message: closing_message || null }),
      }
    ),

  // Public Patient Secure Link (no clinic JWT required)
  getSecureLinkMeta: (token: string) =>
    apiFetch<SecureLinkMeta>(`/api/public/links/${token}`, undefined, true),
  verifySecureLink: (token: string, birth_date: string) =>
    apiFetch<SecureLinkPayload>(
      `/api/public/links/${token}/verify`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ birth_date }),
      },
      true
    ),
};

from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class ClinicContextOut(BaseModel):
    clinic_id: str
    clinic_name: str
    specialty_focus: str
    whatsapp_phone_display: str
    doctor_id: str
    doctor_name: str
    doctor_crm: str
    whatsapp_mode: str
    ai_provider: str


class PatientContactOut(BaseModel):
    id: str
    phone_e164: str
    contact_label: str
    relationship_type: str
    whatsapp_opt_in: bool


class PatientSummaryOut(BaseModel):
    id: str
    full_name: str
    birth_date: date
    sex: str
    cpf_masked: str
    primary_doctor_id: Optional[str] = None
    primary_doctor_name: Optional[str] = None
    allergies_text: Optional[str] = None
    chronic_conditions_text: Optional[str] = None
    primary_phone: Optional[str] = None
    contacts: List[PatientContactOut] = []
    documents_count: int = 0
    unreviewed_exams_count: int = 0
    next_appointment_at: Optional[datetime] = None


class AppointmentOut(BaseModel):
    id: str
    patient_id: str
    patient_name: str
    patient_phone: Optional[str] = None
    doctor_id: str
    doctor_name: str
    starts_at: datetime
    ends_at: datetime
    status: str
    appointment_type: str
    source: str
    notes: Optional[str] = None
    documents_count: int = 0
    unreviewed_exams_count: int = 0


class AppointmentCreateIn(BaseModel):
    patient_id: str
    doctor_id: Optional[str] = None
    starts_at: datetime
    appointment_type: str = "consulta"
    notes: Optional[str] = None


class SlotOut(BaseModel):
    starts_at: datetime
    ends_at: datetime
    label: str


class ExamResultOut(BaseModel):
    id: str
    document_id: str
    exam_date: date
    lab_name: str
    analyte_raw_name: str
    analyte_canonical_code: str
    value_numeric: Optional[float] = None
    value_text: str
    unit: str
    ref_raw_text: str
    flag: str
    source_page: int
    confidence_score: float
    reviewed: bool
    reviewed_at: Optional[datetime] = None


class DocumentOut(BaseModel):
    id: str
    patient_id: str
    source: str
    file_name: str
    mime_type: str
    size_bytes: int
    page_count: int
    document_type: str
    ocr_status: str
    extracted_summary: Optional[str] = None
    created_at: datetime
    preview_url: str
    exam_results: List[ExamResultOut] = []


class PrescriptionItemIn(BaseModel):
    medication_name: str = Field(..., min_length=2)
    dosage: str = Field(..., min_length=1)
    route: str = "Via oral"
    frequency_text: str = Field(..., min_length=2)
    schedule_times: List[str] = Field(default_factory=lambda: ["08:00"])
    meal_relation: str = "Após refeições"
    duration_days: Optional[int] = 30
    friendly_instructions: Optional[str] = None


class PrescriptionItemOut(BaseModel):
    id: str
    medication_name: str
    dosage: str
    route: str
    frequency_text: str
    schedule_times: List[str]
    meal_relation: str
    duration_days: Optional[int] = None
    friendly_instructions: Optional[str] = None


class PrescriptionCreateIn(BaseModel):
    patient_id: str
    appointment_id: Optional[str] = None
    title: str = "Prescrição e Plano Terapêutico"
    chief_complaint: Optional[str] = None
    clinical_notes: Optional[str] = None
    general_instructions: Optional[str] = None
    external_provider: str = "internal_pdf"  # internal_pdf | memed | mevo
    external_prescription_id: Optional[str] = None
    items: List[PrescriptionItemIn] = Field(..., min_length=1)
    follow_up_days: Optional[int] = 60
    follow_up_exams_text: Optional[str] = None
    send_whatsapp_link: bool = True


class PrescriptionOut(BaseModel):
    id: str
    encounter_id: str
    patient_id: str
    doctor_name: str
    doctor_crm: str
    title: str
    external_provider: str
    external_prescription_id: Optional[str] = None
    general_instructions: Optional[str] = None
    approved_at: datetime
    items: List[PrescriptionItemOut] = []
    secure_link_url: Optional[str] = None
    pdf_url: Optional[str] = None


class FollowUpOut(BaseModel):
    id: str
    patient_id: str
    patient_name: str
    patient_phone: Optional[str] = None
    target_date: date
    notify_days_before: int
    expected_exams_text: Optional[str] = None
    status: str
    notified_at: Optional[datetime] = None


class ExamDeltaOut(BaseModel):
    analyte_canonical_code: str
    analyte_name: str
    unit: str
    previous_value: str
    previous_date: date
    latest_value: str
    latest_date: date
    delta_text: str
    direction: str  # up | down | stable
    latest_flag: str


class VitalLogOut(BaseModel):
    id: str
    metric_type: str
    systolic: Optional[int] = None
    diastolic: Optional[int] = None
    value_numeric: Optional[float] = None
    unit: str
    period: str
    alert_flag: str
    raw_message: Optional[str] = None
    recorded_at: datetime


class VitalSummaryOut(BaseModel):
    bp_count: int = 0
    bp_avg_systolic: Optional[int] = None
    bp_avg_diastolic: Optional[int] = None
    glucose_count: int = 0
    glucose_avg: Optional[float] = None
    weight_latest: Optional[float] = None


class PreConsultBriefingOut(BaseModel):
    exam_deltas: List[ExamDeltaOut] = []
    latest_medications: List[str] = []
    vital_summary: VitalSummaryOut
    clipboard_text: str


class EncounterStartIn(BaseModel):
    patient_id: str
    appointment_id: Optional[str] = None
    chief_complaint: Optional[str] = None


class EncounterFinalizeIn(BaseModel):
    appointment_id: Optional[str] = None
    chief_complaint: Optional[str] = None
    clinical_notes: Optional[str] = None
    assessment_plan: Optional[str] = None
    patient_orientations: Optional[str] = None
    requested_exams: List[str] = []
    exam_request_indication: Optional[str] = None
    prescription_title: str = "Prescrição e Plano Terapêutico"
    external_provider: str = "internal_pdf"  # internal_pdf | memed | mevo
    external_prescription_id: Optional[str] = None
    prescription_items: List[PrescriptionItemIn] = []
    follow_up_days: Optional[int] = None
    follow_up_exams_text: Optional[str] = None
    send_whatsapp_link: bool = True


class EncounterOut(BaseModel):
    id: str
    patient_id: str
    appointment_id: Optional[str] = None
    doctor_id: str
    doctor_name: str
    doctor_crm: str = ""
    chief_complaint: Optional[str] = None
    clinical_notes: Optional[str] = None
    assessment_plan: Optional[str] = None
    patient_orientations: Optional[str] = None
    requested_exams: List[str] = []
    exam_request_indication: Optional[str] = None
    exam_request_pdf_url: Optional[str] = None
    prescription_id: Optional[str] = None
    prescription_pdf_url: Optional[str] = None
    secure_link_url: Optional[str] = None
    status: str
    started_at: datetime
    finished_at: Optional[datetime] = None
    duration_minutes: Optional[int] = None
    created_at: datetime


class PatientChartOut(BaseModel):
    patient: PatientSummaryOut
    appointments: List[AppointmentOut] = []
    encounters: List[EncounterOut] = []
    documents: List[DocumentOut] = []
    exam_timeline: List[ExamResultOut] = []
    prescriptions: List[PrescriptionOut] = []
    follow_ups: List[FollowUpOut] = []
    vital_logs: List[VitalLogOut] = []
    briefing: Optional[PreConsultBriefingOut] = None


class WaitlistCreateIn(BaseModel):
    patient_id: str
    preferred_period: str = "qualquer"  # qualquer | manha | tarde
    notes: Optional[str] = None


class WaitlistOut(BaseModel):
    id: str
    patient_id: str
    patient_name: str
    patient_phone: Optional[str] = None
    preferred_period: str
    notes: Optional[str] = None
    status: str
    offered_slot_starts_at: Optional[datetime] = None
    created_at: datetime


class InboxConversationOut(BaseModel):
    phone_e164: str
    patient_names: List[str] = []
    active_patient_id: Optional[str] = None
    selected_doctor_id: Optional[str] = None
    selected_doctor_name: Optional[str] = None
    state: str
    handoff_reason: Optional[str] = None
    last_message_text: str = ""
    last_message_direction: str = "inbound"
    last_message_at: Optional[datetime] = None
    needs_human: bool = False


class InboxReplyIn(BaseModel):
    text: str = Field(..., min_length=1)


class InboxResolveIn(BaseModel):
    closing_message: Optional[str] = None


class SimulatorAudioPresetIn(BaseModel):
    phone_e164: str
    transcript: str = Field(..., min_length=2)


class ReminderOut(BaseModel):
    id: str
    appointment_id: str
    patient_name: str
    patient_phone: Optional[str] = None
    reminder_type: str
    scheduled_for: datetime
    sent_at: Optional[datetime] = None
    status: str


class AuditLogOut(BaseModel):
    id: str
    actor_type: str
    action: str
    resource_type: str
    resource_id: str
    created_at: datetime


class AdminAuditLogOut(AuditLogOut):
    clinic_id: str
    clinic_name: str


class WhatsAppMessageOut(BaseModel):
    id: str
    wamid: str
    phone_e164: str
    patient_id: Optional[str] = None
    direction: str
    message_type: str
    body_text: str
    attachment_document_id: Optional[str] = None
    quick_replies: List[str] = []
    delivery_status: str
    created_at: datetime


class SimulatorTextIn(BaseModel):
    phone_e164: str
    text: str


class SimulatorSyntheticExamIn(BaseModel):
    phone_e164: str
    scenario: str = "endocrino_recente"  # endocrino_recente | cardio_rotina


class SecureLinkVerifyIn(BaseModel):
    birth_date: str  # YYYY-MM-DD or DD/MM/YYYY


class SecureLinkMetaOut(BaseModel):
    valid: bool
    clinic_name: str
    doctor_name: str
    patient_first_name: str
    expires_at: datetime
    locked: bool = False


class SecureLinkPayloadOut(BaseModel):
    clinic_name: str
    doctor_name: str
    doctor_crm: str
    patient_name: str
    prescription: Optional[PrescriptionOut] = None
    patient_orientations: Optional[str] = None
    requested_exams: List[str] = []
    exam_request_indication: Optional[str] = None
    next_follow_up: Optional[FollowUpOut] = None
    pdf_download_url: Optional[str] = None
    exam_request_pdf_url: Optional[str] = None


# ----------------------------------------------------------------------------
# AUTH / MFA / RBAC
# ----------------------------------------------------------------------------
class AuthLoginIn(BaseModel):
    email: str
    password: str


class AuthLoginChallengeOut(BaseModel):
    mfa_required: bool = True
    mfa_challenge_token: str
    user_name: str
    role: str
    mfa_enrolled: bool = False
    otpauth_uri: Optional[str] = None
    dev_totp_hint: Optional[str] = None


class ForgotPasswordIn(BaseModel):
    email: str = Field(..., min_length=5)


class ForgotPasswordOut(BaseModel):
    message: str
    dev_reset_url: Optional[str] = None


class ResetPasswordIn(BaseModel):
    reset_token: str = Field(..., min_length=10)
    new_password: str = Field(..., min_length=6)


class AdminResetPasswordIn(BaseModel):
    new_password: Optional[str] = Field(default=None, min_length=6)
    reset_mfa: bool = False


class AdminResetPasswordOut(BaseModel):
    user_id: str
    full_name: str
    email: str
    role: str
    temporary_password: Optional[str] = None
    mfa_reset: bool = False
    message: str


class AuthMfaVerifyIn(BaseModel):
    mfa_challenge_token: str
    totp_code: str


class AuthUserOut(BaseModel):
    id: str
    clinic_id: str
    clinic_name: str
    full_name: str
    email: str
    role: str
    specialty: Optional[str] = None
    crm: Optional[str] = None
    mfa_enabled: bool
    is_super_admin: bool = False
    is_owner: bool = False
    can_prescribe: bool
    can_edit_exams: bool
    can_manage_clinic: bool
    can_view_all_doctors: bool = False


class AuthTokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: AuthUserOut


# ----------------------------------------------------------------------------
# CLINIC CRUD: PATIENTS, EXAMS EDIT, SCHEDULES, INTEGRATIONS
# ----------------------------------------------------------------------------
class PatientCreateIn(BaseModel):
    full_name: str = Field(..., min_length=3)
    birth_date: date
    sex: str = "F"
    cpf: Optional[str] = None
    primary_doctor_id: Optional[str] = None
    allergies_text: Optional[str] = None
    chronic_conditions_text: Optional[str] = None
    phone_e164: str = Field(..., min_length=10)
    contact_label: str = "Próprio"
    relationship_type: str = "self"  # self | family | caregiver


class PatientUpdateIn(BaseModel):
    full_name: Optional[str] = None
    allergies_text: Optional[str] = None
    chronic_conditions_text: Optional[str] = None
    add_phone_e164: Optional[str] = None
    add_contact_label: Optional[str] = None
    add_relationship_type: Optional[str] = None


class ExamUpdateIn(BaseModel):
    value_text: Optional[str] = None
    value_numeric: Optional[float] = None
    unit: Optional[str] = None
    ref_raw_text: Optional[str] = None
    flag: Optional[str] = None  # normal | high | low | review


class DoctorScheduleDayIn(BaseModel):
    weekday: int = Field(..., ge=0, le=6)
    start_time: str = "08:00"  # HH:MM
    end_time: str = "18:00"  # HH:MM
    slot_duration_min: int = Field(default=30, ge=15, le=120)
    active: bool = True


class DoctorScheduleDayOut(BaseModel):
    weekday: int
    weekday_label: str
    start_time: str
    end_time: str
    slot_duration_min: int
    active: bool


class IntegrationSettingsOut(BaseModel):
    ai_provider: str
    gemini_model: str
    gemini_api_key_configured: bool
    whatsapp_mode: str
    meta_phone_number_id: str
    meta_verify_token: str
    meta_access_token_configured: bool
    meta_app_secret_configured: bool
    webhook_url_hint: str
    suggested_templates: List[dict]


class IntegrationSettingsUpdateIn(BaseModel):
    ai_provider: Optional[str] = None  # heuristic | gemini
    gemini_api_key: Optional[str] = None
    gemini_model: Optional[str] = None
    whatsapp_mode: Optional[str] = None  # simulator | meta
    meta_phone_number_id: Optional[str] = None
    meta_access_token: Optional[str] = None
    meta_app_secret: Optional[str] = None
    meta_verify_token: Optional[str] = None



# ----------------------------------------------------------------------------
# MULTI-CLINIC ONBOARDING & MULTI-DOCTOR TEAM SCHEMAS
# ----------------------------------------------------------------------------
class ClinicRegisterIn(BaseModel):
    clinic_name: str = Field(..., min_length=3)
    specialty_focus: str = "Clínica Médica"
    plan_tier: str = "clinica"  # essential | professional | premium | clinica
    whatsapp_phone_display: str = "+55 11 90000-0000"
    whatsapp_phone_number_id: Optional[str] = None
    owner_full_name: str = Field(..., min_length=3)
    owner_email: str = Field(..., min_length=5)
    owner_password: str = Field(..., min_length=6)
    owner_specialty: str = "Clínica Médica"
    owner_crm: str = Field(..., min_length=4)


class ClinicBillingSummaryOut(BaseModel):
    plan_tier: str
    plan_label: str
    plan_description: str
    base_price_brl: float
    included_doctors: int
    extra_doctor_price_brl: float
    active_doctors_count: int
    extra_doctors_count: int
    monthly_total_brl: float
    next_doctor_increment_brl: float
    next_monthly_total_brl: float


class AdminClinicSummaryOut(BaseModel):
    id: str
    name: str
    specialty_focus: str
    plan_tier: str
    plan_label: str = "Professional"
    included_doctors: int = 1
    extra_doctors_count: int = 0
    unit_extra_doctor_brl: float = 199.0
    monthly_total_brl: float = 199.0
    whatsapp_phone_display: str
    whatsapp_phone_number_id: Optional[str] = None
    whatsapp_has_custom_token: bool = False
    owner_name: Optional[str] = None
    owner_email: Optional[str] = None
    owner_crm: Optional[str] = None
    active: bool
    doctors_count: int = 0
    patients_count: int = 0
    appointments_count: int = 0
    created_at: datetime


class AdminClinicUpdateIn(BaseModel):
    active: Optional[bool] = None
    plan_tier: Optional[str] = None
    whatsapp_phone_display: Optional[str] = None
    whatsapp_phone_number_id: Optional[str] = None
    whatsapp_access_token: Optional[str] = None
    clear_whatsapp_access_token: bool = False


class AdminTeamMemberCreateIn(BaseModel):
    role: str = "doctor"  # doctor | secretary
    full_name: str = Field(..., min_length=3)
    email: str = Field(..., min_length=5)
    password: str = Field(..., min_length=6)
    specialty: Optional[str] = "Clínica Médica"
    crm: Optional[str] = None
    dedicated_whatsapp_phone_number_id: Optional[str] = None


class AdminTeamMemberOut(BaseModel):
    id: str
    clinic_id: str
    full_name: str
    email: str
    role: str
    specialty: Optional[str] = None
    crm: Optional[str] = None
    active: bool = True
    clinic_summary: Optional[AdminClinicSummaryOut] = None


class TeamMemberUpdateIn(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=3)
    email: Optional[str] = Field(default=None, min_length=5)
    specialty: Optional[str] = None
    crm: Optional[str] = None
    active: Optional[bool] = None
    transfer_patients_to_doctor_id: Optional[str] = None


class SecretaryCreateIn(BaseModel):
    full_name: str = Field(..., min_length=3)
    email: str = Field(..., min_length=5)
    password: str = Field(..., min_length=6)
    specialty: str = "Recepção"


class DoctorCreateIn(BaseModel):
    full_name: str = Field(..., min_length=3)
    email: str = Field(..., min_length=5)
    password: str = Field(..., min_length=6)
    specialty: str = Field(..., min_length=2)
    crm: str = Field(..., min_length=4)
    dedicated_whatsapp_phone_number_id: Optional[str] = None
    confirm_billing_upgrade: bool = True


class DoctorOut(BaseModel):
    id: str
    clinic_id: str
    full_name: str
    email: str
    role: str
    specialty: Optional[str] = None
    crm: Optional[str] = None
    mfa_enabled: bool
    active: bool = True


class WhatsAppChannelOut(BaseModel):
    id: str
    clinic_id: str
    phone_number_id: str
    display_phone: str
    default_doctor_id: Optional[str] = None
    default_doctor_name: Optional[str] = None
    active: bool


class SuperAdminOut(BaseModel):
    id: str
    full_name: str
    email: str
    active: bool
    mfa_enrolled: bool
    is_current_user: bool = False
    created_at: datetime


class SuperAdminCreateIn(BaseModel):
    full_name: str = Field(..., min_length=3)
    email: str = Field(..., min_length=5)
    password: str = Field(..., min_length=8)


class SuperAdminUpdateIn(BaseModel):
    active: bool


class ChangeOwnPasswordIn(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8)

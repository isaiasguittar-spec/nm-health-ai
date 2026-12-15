import uuid
from datetime import date, datetime, time, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def new_uuid() -> str:
    return str(uuid.uuid4())


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Clinic(Base):
    __tablename__ = "clinics"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    specialty_focus: Mapped[str] = mapped_column(String(160), default="Endocrinologia e Cardiologia")
    plan_tier: Mapped[str] = mapped_column(String(32), default="clinica")  # essential | professional | premium | clinica
    timezone_name: Mapped[str] = mapped_column(String(64), default="America/Sao_Paulo")
    whatsapp_phone_display: Mapped[str] = mapped_column(String(32), default="+55 11 98888-0000")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), default="")
    mfa_secret: Mapped[str] = mapped_column(String(64), default="")
    role: Mapped[str] = mapped_column(String(32), default="doctor")  # owner | doctor | secretary
    specialty: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    crm: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    mfa_enrolled: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Patient(Base):
    __tablename__ = "patients"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    primary_doctor_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), index=True, nullable=True)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    birth_date: Mapped[date] = mapped_column(Date, nullable=False)
    sex: Mapped[str] = mapped_column(String(16), default="F")
    cpf_masked: Mapped[str] = mapped_column(String(20), default="***.***.***-00")
    cpf_hash: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)
    allergies_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    chronic_conditions_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    contacts: Mapped[list["PatientContact"]] = relationship(
        back_populates="patient", cascade="all, delete-orphan"
    )


class PatientContact(Base):
    """Supports shared family phone numbers (e.g., daughter managing elderly parent)."""

    __tablename__ = "patient_contacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    patient_id: Mapped[str] = mapped_column(String(36), ForeignKey("patients.id"), index=True)
    phone_e164: Mapped[str] = mapped_column(String(24), index=True, nullable=False)
    contact_label: Mapped[str] = mapped_column(String(80), default="Próprio")
    relationship_type: Mapped[str] = mapped_column(String(32), default="self")  # self | family | caregiver
    whatsapp_opt_in: Mapped[bool] = mapped_column(Boolean, default=True)

    patient: Mapped["Patient"] = relationship(back_populates="contacts")


class PatientConsent(Base):
    __tablename__ = "patient_consents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    patient_id: Mapped[str] = mapped_column(String(36), ForeignKey("patients.id"), index=True)
    consent_type: Mapped[str] = mapped_column(String(64), nullable=False)
    granted: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[str] = mapped_column(String(16), default="1.0")
    channel: Mapped[str] = mapped_column(String(32), default="whatsapp")
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class DoctorSchedule(Base):
    __tablename__ = "doctor_schedules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    doctor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)  # 0=Mon .. 6=Sun
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    slot_duration_min: Mapped[int] = mapped_column(Integer, default=30)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Appointment(Base):
    __tablename__ = "appointments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    doctor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    patient_id: Mapped[str] = mapped_column(String(36), ForeignKey("patients.id"), index=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), default="scheduled"
    )  # scheduled | confirmed | checked_in | completed | cancelled | no_show
    appointment_type: Mapped[str] = mapped_column(String(32), default="consulta")  # consulta | retorno
    source: Mapped[str] = mapped_column(String(32), default="whatsapp_ai")  # whatsapp_ai | secretary | followup_auto
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AppointmentReminder(Base):
    __tablename__ = "appointment_reminders"
    __table_args__ = (
        UniqueConstraint("appointment_id", "reminder_type", name="uq_appointment_reminder_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    appointment_id: Mapped[str] = mapped_column(String(36), ForeignKey("appointments.id"), index=True)
    reminder_type: Mapped[str] = mapped_column(String(32), nullable=False)  # confirm_48h | exam_request_48h | alert_24h | alert_2h
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="pending")  # pending | sent | cancelled | failed
    wamid: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)


class PatientDocument(Base):
    __tablename__ = "patient_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    patient_id: Mapped[str] = mapped_column(String(36), ForeignKey("patients.id"), index=True)
    doctor_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), index=True, nullable=True)
    appointment_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("appointments.id"), nullable=True)
    source: Mapped[str] = mapped_column(String(32), default="whatsapp")  # whatsapp | portal_upload
    source_wamid: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(80), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, default=1)
    document_type: Mapped[str] = mapped_column(String(32), default="lab_exam")
    ocr_status: Mapped[str] = mapped_column(String(24), default="ready")  # pending | processing | ready | needs_review | failed
    extracted_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class ExamResult(Base):
    __tablename__ = "exam_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    patient_id: Mapped[str] = mapped_column(String(36), ForeignKey("patients.id"), index=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("patient_documents.id"), index=True)
    exam_date: Mapped[date] = mapped_column(Date, nullable=False)
    lab_name: Mapped[str] = mapped_column(String(120), default="Laboratório não identificado")
    analyte_raw_name: Mapped[str] = mapped_column(String(120), nullable=False)
    analyte_canonical_code: Mapped[str] = mapped_column(String(48), index=True, nullable=False)
    value_numeric: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    value_text: Mapped[str] = mapped_column(String(64), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), default="")
    ref_raw_text: Mapped[str] = mapped_column(String(120), default="")
    flag: Mapped[str] = mapped_column(String(24), default="normal")  # normal | high | low | review
    source_page: Mapped[int] = mapped_column(Integer, default=1)
    confidence_score: Mapped[float] = mapped_column(Float, default=0.95)
    reviewed_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Encounter(Base):
    __tablename__ = "encounters"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    appointment_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("appointments.id"), nullable=True)
    doctor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    patient_id: Mapped[str] = mapped_column(String(36), ForeignKey("patients.id"), index=True)
    chief_complaint: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    clinical_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    assessment_plan: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    patient_orientations: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    requested_exams_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    exam_request_indication: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    exam_request_pdf_storage_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="finalized")  # in_progress | finalized
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Prescription(Base):
    __tablename__ = "prescriptions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    encounter_id: Mapped[str] = mapped_column(String(36), ForeignKey("encounters.id"), index=True)
    patient_id: Mapped[str] = mapped_column(String(36), ForeignKey("patients.id"), index=True)
    doctor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(160), default="Prescrição e Plano Terapêutico")
    external_provider: Mapped[str] = mapped_column(String(32), default="internal_pdf")  # internal_pdf | memed | mevo
    external_prescription_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    pdf_storage_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    general_instructions: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    items: Mapped[list["PrescriptionItem"]] = relationship(
        back_populates="prescription", cascade="all, delete-orphan"
    )


class PrescriptionItem(Base):
    __tablename__ = "prescription_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    prescription_id: Mapped[str] = mapped_column(String(36), ForeignKey("prescriptions.id"), index=True)
    medication_name: Mapped[str] = mapped_column(String(160), nullable=False)
    dosage: Mapped[str] = mapped_column(String(80), nullable=False)
    route: Mapped[str] = mapped_column(String(64), default="Via oral")
    frequency_text: Mapped[str] = mapped_column(String(120), nullable=False)
    schedule_times_csv: Mapped[str] = mapped_column(String(120), default="08:00")
    meal_relation: Mapped[str] = mapped_column(String(48), default="Qualquer horário")
    duration_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    friendly_instructions: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    prescription: Mapped["Prescription"] = relationship(back_populates="items")


class FollowUpPlan(Base):
    __tablename__ = "follow_up_plans"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    patient_id: Mapped[str] = mapped_column(String(36), ForeignKey("patients.id"), index=True)
    doctor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    origin_encounter_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("encounters.id"), nullable=True)
    target_date: Mapped[date] = mapped_column(Date, nullable=False)
    notify_days_before: Mapped[int] = mapped_column(Integer, default=10)
    expected_exams_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="scheduled_wait")  # scheduled_wait | notified | booked | dismissed
    notified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    booked_appointment_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("appointments.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class SecureLink(Base):
    __tablename__ = "secure_links"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    patient_id: Mapped[str] = mapped_column(String(36), ForeignKey("patients.id"), index=True)
    resource_type: Mapped[str] = mapped_column(String(32), default="prescription_pack")
    resource_id: Mapped[str] = mapped_column(String(36), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    max_failed_attempts: Mapped[int] = mapped_column(Integer, default=5)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_accessed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class ConversationSession(Base):
    __tablename__ = "conversation_sessions"
    __table_args__ = (UniqueConstraint("clinic_id", "phone_e164", name="uq_clinic_phone_session"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    phone_e164: Mapped[str] = mapped_column(String(24), index=True, nullable=False)
    active_patient_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("patients.id"), nullable=True)
    selected_doctor_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    state: Mapped[str] = mapped_column(
        String(48), default="idle"
    )  # idle | awaiting_patient_disambiguation | choose_doctor | booking_choose_slot | human_handoff
    context_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    handoff_reason: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class WhatsAppChannel(Base):
    """Maps each Meta WhatsApp phone_number_id to a specific clinic (and optional dedicated doctor)."""

    __tablename__ = "whatsapp_channels"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    phone_number_id: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    display_phone: Mapped[str] = mapped_column(String(32), default="+55 11 98888-0000")
    default_doctor_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    access_token: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # Optional encrypted per-clinic WABA token
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class WhatsAppMessage(Base):
    __tablename__ = "whatsapp_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    wamid: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    phone_e164: Mapped[str] = mapped_column(String(24), index=True, nullable=False)
    patient_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("patients.id"), nullable=True)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)  # inbound | outbound
    message_type: Mapped[str] = mapped_column(String(24), default="text")  # text | document | image | template
    body_text: Mapped[str] = mapped_column(Text, default="")
    attachment_document_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("patient_documents.id"), nullable=True)
    quick_replies_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    delivery_status: Mapped[str] = mapped_column(String(24), default="delivered")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    actor_type: Mapped[str] = mapped_column(String(24), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(48), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(64), nullable=False)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class WaitlistEntry(Base):
    """Smart Waitlist: automatically notified via WhatsApp when an appointment is cancelled."""

    __tablename__ = "waitlist_entries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    patient_id: Mapped[str] = mapped_column(String(36), ForeignKey("patients.id"), index=True)
    doctor_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True)
    preferred_period: Mapped[str] = mapped_column(String(24), default="qualquer")  # qualquer | manha | tarde
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="waiting")  # waiting | offered | booked | expired
    offered_slot_starts_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    offered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class PatientVitalLog(Base):
    """Patient-reported home BP, capillary glucose, or weight sent via WhatsApp."""

    __tablename__ = "patient_vital_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    clinic_id: Mapped[str] = mapped_column(String(36), ForeignKey("clinics.id"), index=True)
    patient_id: Mapped[str] = mapped_column(String(36), ForeignKey("patients.id"), index=True)
    metric_type: Mapped[str] = mapped_column(String(32), nullable=False)  # blood_pressure | glucose | weight
    systolic: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    diastolic: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    value_numeric: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String(24), default="mmHg")
    period: Mapped[str] = mapped_column(String(24), default="geral")  # jejum | manha | tarde | noite | pos_prandial | geral
    alert_flag: Mapped[str] = mapped_column(String(24), default="normal")  # normal | attention | emergency
    raw_message: Mapped[Optional[str]] = mapped_column(String(240), nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class PlatformSetting(Base):
    """Persistent global Super Admin infrastructure settings (Gemini & Meta Cloud API) surviving restarts."""

    __tablename__ = "platform_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

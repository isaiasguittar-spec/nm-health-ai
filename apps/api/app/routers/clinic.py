import secrets
import string
from datetime import time
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import (
    AuthContext,
    check_patient_access,
    generate_totp_secret,
    get_auth_context,
    hash_password,
    require_clinic_member,
    require_owner,
    require_super_admin,
)
from app.core.config import settings
from app.core.database import get_db
from app.core.security import record_audit
from app.models.domain import (
    Appointment,
    AppointmentReminder,
    AuditLog,
    DoctorSchedule,
    ExamResult,
    FollowUpPlan,
    Patient,
    PatientDocument,
    User,
    WaitlistEntry,
    WhatsAppChannel,
)
from app.schemas.api import (
    AdminResetPasswordIn,
    AdminResetPasswordOut,
    AppointmentCreateIn,
    AppointmentOut,
    AuditLogOut,
    ClinicBillingSummaryOut,
    ClinicContextOut,
    DoctorCreateIn,
    DoctorOut,
    DoctorScheduleDayIn,
    DoctorScheduleDayOut,
    FollowUpOut,
    IntegrationSettingsOut,
    IntegrationSettingsUpdateIn,
    ReminderOut,
    SecretaryCreateIn,
    SlotOut,
    TeamMemberUpdateIn,
    WaitlistCreateIn,
    WaitlistOut,
    WhatsAppChannelOut,
)
from app.services.billing import calculate_clinic_billing
from app.services.export_service import build_clinic_backup_zip
from app.services.platform_settings import persist_platform_settings
from app.services.meta_whatsapp import SUGGESTED_META_UTILITY_TEMPLATES
from app.services.scheduling import book_appointment, get_primary_phone, list_available_slots
from app.services.whatsapp_engine import (
    dispatch_follow_up_reminder,
    dispatch_pending_reminders,
    dispatch_single_reminder,
    offer_freed_slot_to_waitlist,
)

router = APIRouter(prefix="/api", tags=["Clínica, Agenda e Integrações"])

WEEKDAY_LABELS = [
    "Segunda-feira",
    "Terça-feira",
    "Quarta-feira",
    "Quinta-feira",
    "Sexta-feira",
    "Sábado",
    "Domingo",
]


@router.get("/context", response_model=ClinicContextOut)
def get_context(auth: AuthContext = Depends(get_auth_context)):
    return ClinicContextOut(
        clinic_id=auth.clinic.id,
        clinic_name=auth.clinic.name,
        specialty_focus=auth.clinic.specialty_focus,
        whatsapp_phone_display=auth.clinic.whatsapp_phone_display,
        doctor_id=auth.doctor.id,
        doctor_name=auth.doctor.full_name,
        doctor_crm=auth.doctor.crm or "",
        whatsapp_mode=settings.whatsapp_mode,
        ai_provider=settings.ai_provider,
    )


@router.get("/billing/summary", response_model=ClinicBillingSummaryOut)
def get_billing_summary(
    auth: AuthContext = Depends(require_clinic_member),
    db: Session = Depends(get_db),
):
    """Return current clinic subscription plan, active doctor seats, and projected cost for adding 1 doctor."""
    docs_count = (
        db.scalar(
            select(func.count(User.id)).where(
                User.clinic_id == auth.clinic.id,
                User.role.in_(["owner", "doctor"]),
                User.active.is_(True),
            )
        )
        or 1
    )
    return ClinicBillingSummaryOut(**calculate_clinic_billing(auth.clinic.plan_tier, docs_count))


@router.get("/team", response_model=List[DoctorOut])
def list_clinic_team_for_owner(
    auth: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db),
):
    """List all clinic professionals (owners, doctors, and secretaries — active and inactive) for the clinic director."""
    members = db.scalars(
        select(User)
        .where(User.clinic_id == auth.clinic.id, User.role.in_(["owner", "doctor", "secretary"]))
        .order_by(User.active.desc(), User.role.asc(), User.full_name.asc())
    ).all()
    return [
        DoctorOut(
            id=u.id,
            clinic_id=u.clinic_id,
            full_name=u.full_name,
            email=u.email,
            role=u.role,
            specialty=u.specialty,
            crm=u.crm,
            mfa_enabled=u.mfa_enabled,
            active=bool(u.active),
        )
        for u in members
    ]


@router.post("/team/secretaries", response_model=DoctorOut)
def owner_add_secretary(
    payload: SecretaryCreateIn,
    auth: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db),
):
    """Allow the clinic director to add a secretary directly (no extra monthly fee)."""
    email_clean = payload.email.strip().lower()
    if db.scalar(select(User).where(User.email == email_clean)):
        raise HTTPException(status_code=409, detail="Já existe um usuário com este e-mail.")

    new_sec = User(
        clinic_id=auth.clinic.id,
        full_name=payload.full_name.strip(),
        email=email_clean,
        password_hash=hash_password(payload.password),
        mfa_secret=generate_totp_secret(),
        role="secretary",
        specialty=(payload.specialty or "Recepção").strip(),
        crm=None,
        mfa_enabled=True,
        mfa_enrolled=False,
        active=True,
    )
    db.add(new_sec)
    db.flush()

    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action="owner_add_secretary",
        resource_type="user",
        resource_id=new_sec.id,
    )
    db.commit()
    return DoctorOut(
        id=new_sec.id,
        clinic_id=new_sec.clinic_id,
        full_name=new_sec.full_name,
        email=new_sec.email,
        role=new_sec.role,
        specialty=new_sec.specialty,
        crm=new_sec.crm,
        mfa_enabled=new_sec.mfa_enabled,
        active=bool(new_sec.active),
    )


@router.patch("/team/{user_id}", response_model=DoctorOut)
def owner_update_team_member(
    user_id: str,
    payload: TeamMemberUpdateIn,
    auth: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db),
):
    """Allow the clinic director to edit doctor/secretary data or deactivate/reactivate them (updating billing & transferring patients)."""
    target = db.get(User, user_id)
    if not target or target.clinic_id != auth.clinic.id or target.role == "super_admin":
        raise HTTPException(status_code=404, detail="Profissional não encontrado nesta clínica.")

    if payload.full_name is not None:
        target.full_name = payload.full_name.strip()

    if payload.email is not None:
        email_clean = payload.email.strip().lower()
        if email_clean != target.email:
            if db.scalar(select(User).where(User.email == email_clean, User.id != target.id)):
                raise HTTPException(status_code=409, detail="Já existe outro usuário cadastrado com este e-mail.")
            target.email = email_clean

    if payload.specialty is not None:
        target.specialty = payload.specialty.strip() or target.specialty

    if payload.crm is not None and target.role in ("owner", "doctor"):
        target.crm = payload.crm.strip() or None

    action_name = "owner_update_team_member"
    if payload.active is not None and payload.active != bool(target.active):
        if payload.active is False:
            if target.id == auth.user.id:
                raise HTTPException(
                    status_code=400,
                    detail="Você não pode desativar a sua própria conta enquanto estiver conectado nela.",
                )
            if target.role in ("owner", "doctor"):
                active_docs = (
                    db.scalar(
                        select(func.count(User.id)).where(
                            User.clinic_id == auth.clinic.id,
                            User.role.in_(["owner", "doctor"]),
                            User.active.is_(True),
                        )
                    )
                    or 0
                )
                if active_docs <= 1:
                    raise HTTPException(
                        status_code=400,
                        detail="A clínica precisa manter pelo menos 1 médico ativo.",
                    )
                if payload.transfer_patients_to_doctor_id:
                    dest_doc = db.get(User, payload.transfer_patients_to_doctor_id)
                    if (
                        not dest_doc
                        or dest_doc.clinic_id != auth.clinic.id
                        or dest_doc.role not in ("owner", "doctor")
                        or not dest_doc.active
                        or dest_doc.id == target.id
                    ):
                        raise HTTPException(status_code=400, detail="Médico de destino inválido para transferência de pacientes.")
                    patients_to_move = db.scalars(
                        select(Patient).where(
                            Patient.clinic_id == auth.clinic.id, Patient.primary_doctor_id == target.id
                        )
                    ).all()
                    for p in patients_to_move:
                        p.primary_doctor_id = dest_doc.id

        target.active = payload.active
        action_name = "owner_reactivate_team_member" if payload.active else "owner_deactivate_team_member"

    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action=action_name,
        resource_type="user",
        resource_id=target.id,
    )
    db.commit()
    return DoctorOut(
        id=target.id,
        clinic_id=target.clinic_id,
        full_name=target.full_name,
        email=target.email,
        role=target.role,
        specialty=target.specialty,
        crm=target.crm,
        mfa_enabled=target.mfa_enabled,
        active=bool(target.active),
    )


@router.post("/team/{user_id}/reset-password", response_model=AdminResetPasswordOut)
def owner_reset_member_password(
    user_id: str,
    payload: AdminResetPasswordIn,
    auth: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db),
):
    """Allow the clinic owner to reset password or MFA of any doctor/secretary inside their own clinic."""
    target = db.get(User, user_id)
    if not target or target.clinic_id != auth.clinic.id or target.role == "super_admin":
        raise HTTPException(status_code=404, detail="Profissional não encontrado nesta clínica.")

    temp_pwd: Optional[str] = None
    if not payload.reset_mfa or payload.new_password:
        alphabet = string.ascii_letters + string.digits
        temp_pwd = (
            payload.new_password.strip()
            if payload.new_password
            else "Nm@" + "".join(secrets.choice(alphabet) for _ in range(7))
        )
        target.password_hash = hash_password(temp_pwd)

    if payload.reset_mfa:
        target.mfa_secret = generate_totp_secret()
        target.mfa_enrolled = False

    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action="owner_reset_mfa" if (payload.reset_mfa and not temp_pwd) else "owner_reset_password",
        resource_type="user",
        resource_id=target.id,
    )
    db.commit()
    return AdminResetPasswordOut(
        user_id=target.id,
        full_name=target.full_name,
        email=target.email,
        role=target.role,
        temporary_password=temp_pwd,
        mfa_reset=payload.reset_mfa,
        message=(
            f"MFA de {target.full_name} redefinido com sucesso."
            if (payload.reset_mfa and not temp_pwd)
            else f"Nova senha temporária gerada para {target.full_name}."
        ),
    )


@router.get("/doctors", response_model=List[DoctorOut])
def list_doctors(auth: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)):
    docs = db.scalars(
        select(User)
        .where(User.clinic_id == auth.clinic.id, User.role.in_(["owner", "doctor"]), User.active.is_(True))
        .order_by(User.full_name.asc())
    ).all()
    return [
        DoctorOut(
            id=d.id,
            clinic_id=d.clinic_id,
            full_name=d.full_name,
            email=d.email,
            role=d.role,
            specialty=d.specialty,
            crm=d.crm,
            mfa_enabled=d.mfa_enabled,
            active=bool(d.active),
        )
        for d in docs
    ]


@router.post("/doctors", response_model=DoctorOut)
def add_doctor(
    payload: DoctorCreateIn,
    auth: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db),
):
    """Add an additional doctor to the authenticated clinic (with automatic per-seat billing confirmation & audit)."""
    email_clean = payload.email.strip().lower()
    if db.scalar(select(User).where(User.email == email_clean)):
        raise HTTPException(status_code=409, detail="Já existe um usuário com este e-mail.")

    docs_before = (
        db.scalar(
            select(func.count(User.id)).where(
                User.clinic_id == auth.clinic.id,
                User.role.in_(["owner", "doctor"]),
                User.active.is_(True),
            )
        )
        or 1
    )
    billing_before = calculate_clinic_billing(auth.clinic.plan_tier, docs_before)
    if billing_before["next_doctor_increment_brl"] > 0 and not payload.confirm_billing_upgrade:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Confirme o acréscimo automático de +R$ {billing_before['next_doctor_increment_brl']:.2f}/mês "
                f"(nova mensalidade: R$ {billing_before['next_monthly_total_brl']:.2f}/mês) para adicionar este médico."
            ),
        )

    new_doc = User(
        clinic_id=auth.clinic.id,
        full_name=payload.full_name.strip(),
        email=email_clean,
        password_hash=hash_password(payload.password),
        mfa_secret=generate_totp_secret(),
        role="doctor",
        specialty=payload.specialty.strip(),
        crm=payload.crm.strip(),
        mfa_enabled=True,
    )
    db.add(new_doc)
    db.flush()

    for weekday in range(0, 5):
        db.add(
            DoctorSchedule(
                clinic_id=auth.clinic.id,
                doctor_id=new_doc.id,
                weekday=weekday,
                start_time=time(8, 0),
                end_time=time(18, 0),
                slot_duration_min=30,
                active=True,
            )
        )

    if payload.dedicated_whatsapp_phone_number_id and payload.dedicated_whatsapp_phone_number_id.strip():
        pn_id = payload.dedicated_whatsapp_phone_number_id.strip()
        if db.scalar(select(WhatsAppChannel).where(WhatsAppChannel.phone_number_id == pn_id)):
            raise HTTPException(status_code=409, detail="Este phone_number_id já está vinculado a outro canal.")
        db.add(
            WhatsAppChannel(
                clinic_id=auth.clinic.id,
                phone_number_id=pn_id,
                display_phone=f"Canal dedicado — {new_doc.full_name}",
                default_doctor_id=new_doc.id,
                active=True,
            )
        )

    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action=(
            f"add_clinic_doctor_seat:{billing_before['plan_tier']}:"
            f"{docs_before + 1}docs:BRL{billing_before['next_monthly_total_brl']:.2f}"
        ),
        resource_type="user",
        resource_id=new_doc.id,
    )
    db.commit()
    return DoctorOut(
        id=new_doc.id,
        clinic_id=new_doc.clinic_id,
        full_name=new_doc.full_name,
        email=new_doc.email,
        role=new_doc.role,
        specialty=new_doc.specialty,
        crm=new_doc.crm,
        mfa_enabled=new_doc.mfa_enabled,
    )


@router.get("/whatsapp-channels", response_model=List[WhatsAppChannelOut])
def list_whatsapp_channels(auth: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)):
    channels = db.scalars(
        select(WhatsAppChannel).where(WhatsAppChannel.clinic_id == auth.clinic.id)
    ).all()
    out: List[WhatsAppChannelOut] = []
    for ch in channels:
        doc = db.get(User, ch.default_doctor_id) if ch.default_doctor_id else None
        out.append(
            WhatsAppChannelOut(
                id=ch.id,
                clinic_id=ch.clinic_id,
                phone_number_id=ch.phone_number_id,
                display_phone=ch.display_phone,
                default_doctor_id=ch.default_doctor_id,
                default_doctor_name=doc.full_name if doc else None,
                active=ch.active,
            )
        )
    return out


def _resolve_clinic_doctor(db: Session, auth: AuthContext, doctor_id: Optional[str]) -> User:
    if auth.is_restricted_doctor:
        return auth.user
    if doctor_id:
        doc = db.get(User, doctor_id)
        if not doc or doc.clinic_id != auth.clinic.id or doc.role not in ("owner", "doctor"):
            raise HTTPException(status_code=404, detail="Médico não encontrado nesta clínica.")
        return doc
    return auth.doctor


@router.get("/slots", response_model=List[SlotOut])
def get_slots(
    days_ahead: int = 7,
    limit: int = 12,
    doctor_id: Optional[str] = None,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    target_doc = _resolve_clinic_doctor(db, auth, doctor_id)
    slots = list_available_slots(db, clinic_id=auth.clinic.id, doctor_id=target_doc.id, days_ahead=days_ahead, limit=limit)
    return [SlotOut(**s) for s in slots]


@router.get("/schedules", response_model=List[DoctorScheduleDayOut])
def get_schedules(
    doctor_id: Optional[str] = None,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    target_doc = _resolve_clinic_doctor(db, auth, doctor_id)
    rows = db.scalars(
        select(DoctorSchedule).where(
            DoctorSchedule.clinic_id == auth.clinic.id,
            DoctorSchedule.doctor_id == target_doc.id,
        )
    ).all()
    by_day = {r.weekday: r for r in rows}
    result: List[DoctorScheduleDayOut] = []
    for wd in range(0, 7):
        s = by_day.get(wd)
        result.append(
            DoctorScheduleDayOut(
                weekday=wd,
                weekday_label=WEEKDAY_LABELS[wd],
                start_time=s.start_time.strftime("%H:%M") if s else "08:00",
                end_time=s.end_time.strftime("%H:%M") if s else "18:00",
                slot_duration_min=s.slot_duration_min if s else 30,
                active=bool(s and s.active),
            )
        )
    return result


@router.put("/schedules", response_model=List[DoctorScheduleDayOut])
def update_schedules(
    days: List[DoctorScheduleDayIn],
    doctor_id: Optional[str] = None,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    target_doc = _resolve_clinic_doctor(db, auth, doctor_id)
    existing = db.scalars(
        select(DoctorSchedule).where(
            DoctorSchedule.clinic_id == auth.clinic.id,
            DoctorSchedule.doctor_id == target_doc.id,
        )
    ).all()
    by_day = {r.weekday: r for r in existing}

    for day in days:
        try:
            sh, sm = [int(x) for x in day.start_time.split(":", 1)]
            eh, em = [int(x) for x in day.end_time.split(":", 1)]
            st = time(sh, sm)
            et = time(eh, em)
            if et <= st and day.active:
                raise ValueError("Horário final deve ser maior que o inicial.")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Horário inválido no dia {day.weekday}: {exc}")

        row = by_day.get(day.weekday)
        if row:
            row.start_time = st
            row.end_time = et
            row.slot_duration_min = day.slot_duration_min
            row.active = day.active
        else:
            db.add(
                DoctorSchedule(
                    clinic_id=auth.clinic.id,
                    doctor_id=target_doc.id,
                    weekday=day.weekday,
                    start_time=st,
                    end_time=et,
                    slot_duration_min=day.slot_duration_min,
                    active=day.active,
                )
            )

    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action="update_doctor_schedule",
        resource_type="doctor_schedule",
        resource_id=target_doc.id,
    )
    db.commit()
    return get_schedules(doctor_id=target_doc.id, auth=auth, db=db)


@router.get("/appointments", response_model=List[AppointmentOut])
def list_appointments(
    doctor_id: Optional[str] = None,
    auth: AuthContext = Depends(require_clinic_member),
    db: Session = Depends(get_db),
):
    stmt = select(Appointment).where(Appointment.clinic_id == auth.clinic.id)
    effective_doctor_id = auth.user.id if auth.is_restricted_doctor else doctor_id
    if effective_doctor_id:
        stmt = stmt.where(Appointment.doctor_id == effective_doctor_id)
    appts = db.scalars(stmt.order_by(Appointment.starts_at.asc())).all()

    out: List[AppointmentOut] = []
    for a in appts:
        patient = db.get(Patient, a.patient_id)
        doc_obj = db.get(User, a.doctor_id)
        doc_count = (
            db.scalar(
                select(func.count(PatientDocument.id)).where(
                    PatientDocument.clinic_id == auth.clinic.id,
                    PatientDocument.patient_id == a.patient_id,
                )
            )
            or 0
        )
        unrev_count = (
            db.scalar(
                select(func.count(ExamResult.id)).where(
                    ExamResult.clinic_id == auth.clinic.id,
                    ExamResult.patient_id == a.patient_id,
                    ExamResult.reviewed_at.is_(None),
                )
            )
            or 0
        )
        out.append(
            AppointmentOut(
                id=a.id,
                patient_id=a.patient_id,
                patient_name=patient.full_name if patient else "Paciente",
                patient_phone=get_primary_phone(db, a.patient_id),
                doctor_id=a.doctor_id,
                doctor_name=doc_obj.full_name if doc_obj else auth.doctor.full_name,
                starts_at=a.starts_at,
                ends_at=a.ends_at,
                status=a.status,
                appointment_type=a.appointment_type,
                source=a.source,
                notes=a.notes,
                documents_count=doc_count,
                unreviewed_exams_count=unrev_count,
            )
        )
    return out


@router.post("/appointments", response_model=AppointmentOut)
def create_appointment(
    payload: AppointmentCreateIn,
    auth: AuthContext = Depends(require_clinic_member),
    db: Session = Depends(get_db),
):
    patient = db.get(Patient, payload.patient_id)
    if not patient or patient.clinic_id != auth.clinic.id:
        raise HTTPException(status_code=404, detail="Paciente não encontrado.")
    target_doc = _resolve_clinic_doctor(db, auth, payload.doctor_id or patient.primary_doctor_id)
    try:
        appt = book_appointment(
            db,
            clinic_id=auth.clinic.id,
            doctor_id=target_doc.id,
            patient_id=patient.id,
            starts_at=payload.starts_at,
            appointment_type=payload.appointment_type,
            source=auth.user.role,
            notes=payload.notes,
            actor_type="user",
            actor_id=auth.user.id,
        )
        db.commit()
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    return AppointmentOut(
        id=appt.id,
        patient_id=appt.patient_id,
        patient_name=patient.full_name,
        patient_phone=get_primary_phone(db, patient.id),
        doctor_id=appt.doctor_id,
        doctor_name=target_doc.full_name,
        starts_at=appt.starts_at,
        ends_at=appt.ends_at,
        status=appt.status,
        appointment_type=appt.appointment_type,
        source=appt.source,
        notes=appt.notes,
    )


@router.patch("/appointments/{appointment_id}/status")
def update_appointment_status(
    appointment_id: str,
    status: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    appt = db.get(Appointment, appointment_id)
    if not appt or appt.clinic_id != auth.clinic.id:
        raise HTTPException(status_code=404, detail="Consulta não encontrada.")
    if status not in ("scheduled", "confirmed", "checked_in", "completed", "cancelled", "no_show"):
        raise HTTPException(status_code=400, detail="Status inválido.")
    appt.status = status
    waitlist_offered = 0
    if status == "cancelled":
        appt_doctor = db.get(User, appt.doctor_id) or auth.doctor
        waitlist_offered = offer_freed_slot_to_waitlist(
            db,
            clinic=auth.clinic,
            doctor=appt_doctor,
            freed_starts_at=appt.starts_at,
            exclude_patient_id=appt.patient_id,
        )
    db.commit()
    return {"id": appt.id, "status": appt.status, "waitlist_offered_count": waitlist_offered}


@router.get("/waitlist", response_model=List[WaitlistOut])
def list_waitlist(auth: AuthContext = Depends(require_clinic_member), db: Session = Depends(get_db)):
    stmt = select(WaitlistEntry).where(WaitlistEntry.clinic_id == auth.clinic.id)
    if auth.is_restricted_doctor:
        stmt = stmt.where(WaitlistEntry.doctor_id == auth.user.id)
    entries = db.scalars(stmt.order_by(WaitlistEntry.created_at.asc())).all()
    out: List[WaitlistOut] = []
    for e in entries:
        p = db.get(Patient, e.patient_id)
        out.append(
            WaitlistOut(
                id=e.id,
                patient_id=e.patient_id,
                patient_name=p.full_name if p else "Paciente",
                patient_phone=get_primary_phone(db, e.patient_id),
                preferred_period=e.preferred_period,
                notes=e.notes,
                status=e.status,
                offered_slot_starts_at=e.offered_slot_starts_at,
                created_at=e.created_at,
            )
        )
    return out


@router.post("/waitlist", response_model=WaitlistOut)
def add_to_waitlist(
    payload: WaitlistCreateIn,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    patient = db.get(Patient, payload.patient_id)
    if not patient or patient.clinic_id != auth.clinic.id:
        raise HTTPException(status_code=404, detail="Paciente não encontrado.")
    target_wl_doc_id = (
        auth.user.id if auth.is_doctor else (patient.primary_doctor_id or auth.doctor.id)
    )
    entry = WaitlistEntry(
        clinic_id=auth.clinic.id,
        patient_id=patient.id,
        doctor_id=target_wl_doc_id,
        preferred_period=payload.preferred_period,
        notes=payload.notes,
        status="waiting",
    )
    db.add(entry)
    db.flush()
    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action="add_waitlist_entry",
        resource_type="waitlist_entry",
        resource_id=entry.id,
    )
    db.commit()
    return WaitlistOut(
        id=entry.id,
        patient_id=entry.patient_id,
        patient_name=patient.full_name,
        patient_phone=get_primary_phone(db, patient.id),
        preferred_period=entry.preferred_period,
        notes=entry.notes,
        status=entry.status,
        offered_slot_starts_at=entry.offered_slot_starts_at,
        created_at=entry.created_at,
    )


@router.delete("/waitlist/{entry_id}")
def remove_from_waitlist(
    entry_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    entry = db.get(WaitlistEntry, entry_id)
    if not entry or entry.clinic_id != auth.clinic.id:
        raise HTTPException(status_code=404, detail="Registro da lista de espera não encontrado.")
    db.delete(entry)
    db.commit()
    return {"deleted": True}


@router.get("/reminders", response_model=List[ReminderOut])
def list_reminders(auth: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(AppointmentReminder)
        .where(AppointmentReminder.clinic_id == auth.clinic.id)
        .order_by(AppointmentReminder.scheduled_for.asc())
        .limit(50)
    ).all()
    out: List[ReminderOut] = []
    for r in rows:
        appt = db.get(Appointment, r.appointment_id)
        if auth.is_restricted_doctor and (not appt or appt.doctor_id != auth.user.id):
            continue
        patient = db.get(Patient, appt.patient_id) if appt else None
        out.append(
            ReminderOut(
                id=r.id,
                appointment_id=r.appointment_id,
                patient_name=patient.full_name if patient else "Paciente",
                patient_phone=get_primary_phone(db, patient.id) if patient else None,
                reminder_type=r.reminder_type,
                scheduled_for=r.scheduled_for,
                sent_at=r.sent_at,
                status=r.status,
            )
        )
    return out


@router.post("/reminders/dispatch")
def trigger_reminders(auth: AuthContext = Depends(require_clinic_member), db: Session = Depends(get_db)):
    sent = dispatch_pending_reminders(db, auth.clinic, auth.doctor, force_all=True, respect_quiet_hours=False)
    return {"sent_count": sent}


@router.post("/reminders/{reminder_id}/send")
def send_single_reminder_manual(
    reminder_id: str,
    auth: AuthContext = Depends(require_clinic_member),
    db: Session = Depends(get_db),
):
    rem = db.get(AppointmentReminder, reminder_id)
    if not rem or rem.clinic_id != auth.clinic.id:
        raise HTTPException(status_code=404, detail="Alerta não encontrado.")
    try:
        msg = dispatch_single_reminder(db, auth.clinic, auth.doctor, rem)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"id": rem.id, "status": rem.status, "wamid": msg.wamid}


@router.get("/follow-ups", response_model=List[FollowUpOut])
def list_follow_ups(auth: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)):
    stmt = select(FollowUpPlan).where(FollowUpPlan.clinic_id == auth.clinic.id)
    if auth.is_restricted_doctor:
        stmt = stmt.where(FollowUpPlan.doctor_id == auth.user.id)
    plans = db.scalars(stmt.order_by(FollowUpPlan.target_date.asc())).all()
    out: List[FollowUpOut] = []
    for fu in plans:
        patient = db.get(Patient, fu.patient_id)
        out.append(
            FollowUpOut(
                id=fu.id,
                patient_id=fu.patient_id,
                patient_name=patient.full_name if patient else "Paciente",
                patient_phone=get_primary_phone(db, fu.patient_id),
                target_date=fu.target_date,
                notify_days_before=fu.notify_days_before,
                expected_exams_text=fu.expected_exams_text,
                status=fu.status,
                notified_at=fu.notified_at,
            )
        )
    return out


@router.post("/follow-ups/{follow_up_id}/notify")
def notify_follow_up(
    follow_up_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    fu = db.get(FollowUpPlan, follow_up_id)
    if not fu or fu.clinic_id != auth.clinic.id:
        raise HTTPException(status_code=404, detail="Plano de retorno não encontrado.")
    msg = dispatch_follow_up_reminder(db, auth.clinic, auth.doctor, fu)
    return {"follow_up_id": fu.id, "status": fu.status, "wamid": msg.wamid}


@router.get("/audit-logs", response_model=List[AuditLogOut])
def list_audit_logs(limit: int = 30, auth: AuthContext = Depends(get_auth_context), db: Session = Depends(get_db)):
    logs = db.scalars(
        select(AuditLog)
        .where(AuditLog.clinic_id == auth.clinic.id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
    ).all()
    return [
        AuditLogOut(
            id=l.id,
            actor_type=l.actor_type,
            action=l.action,
            resource_type=l.resource_type,
            resource_id=l.resource_id,
            created_at=l.created_at,
        )
        for l in logs
    ]


@router.get("/integrations/settings", response_model=IntegrationSettingsOut)
def get_integration_settings(auth: AuthContext = Depends(require_super_admin)):
    return IntegrationSettingsOut(
        ai_provider=settings.ai_provider,
        gemini_model=settings.gemini_model,
        gemini_api_key_configured=bool(settings.gemini_api_key.strip()),
        whatsapp_mode=settings.whatsapp_mode,
        meta_phone_number_id=settings.meta_phone_number_id,
        meta_verify_token=settings.meta_verify_token,
        meta_access_token_configured=bool(settings.meta_access_token.strip()),
        meta_app_secret_configured=bool(settings.meta_app_secret.strip()),
        webhook_url_hint=f"{settings.frontend_base_url.rstrip('/')}/api/webhooks/whatsapp",
        suggested_templates=SUGGESTED_META_UTILITY_TEMPLATES,
    )


@router.patch("/integrations/settings", response_model=IntegrationSettingsOut)
def update_integration_settings(
    payload: IntegrationSettingsUpdateIn,
    auth: AuthContext = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Persistent update of AI/WhatsApp integration parameters (encrypted at rest, never returns secrets)."""
    updates: dict[str, str] = {}
    if payload.ai_provider in ("heuristic", "gemini", "vertex"):
        updates["ai_provider"] = payload.ai_provider
    if payload.gemini_api_key is not None and payload.gemini_api_key.strip():
        updates["gemini_api_key"] = payload.gemini_api_key.strip()
    if payload.gemini_model is not None and payload.gemini_model.strip():
        updates["gemini_model"] = payload.gemini_model.strip()

    if payload.whatsapp_mode in ("simulator", "meta"):
        updates["whatsapp_mode"] = payload.whatsapp_mode
    if payload.meta_phone_number_id is not None and payload.meta_phone_number_id.strip():
        updates["meta_phone_number_id"] = payload.meta_phone_number_id.strip()
    if payload.meta_access_token is not None and payload.meta_access_token.strip():
        updates["meta_access_token"] = payload.meta_access_token.strip()
    if payload.meta_app_secret is not None and payload.meta_app_secret.strip():
        updates["meta_app_secret"] = payload.meta_app_secret.strip()
    if payload.meta_verify_token is not None and payload.meta_verify_token.strip():
        updates["meta_verify_token"] = payload.meta_verify_token.strip()

    if updates:
        persist_platform_settings(db, updates)

    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action="update_integration_settings",
        resource_type="clinic",
        resource_id=auth.clinic.id,
    )
    db.commit()
    return get_integration_settings(auth=auth)


@router.get("/clinic/backup-zip")
def export_clinic_full_backup_zip(
    auth: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db),
):
    """Clinic Director downloads full clinic backup ZIP (all patients' PDFs + JSON + original uploaded exams)."""
    zip_bytes, filename = build_clinic_backup_zip(db, auth.clinic)
    record_audit(
        db,
        clinic_id=auth.clinic.id,
        actor_type="user",
        actor_id=auth.user.id,
        action="export_clinic_full_backup_zip",
        resource_type="clinic",
        resource_id=auth.clinic.id,
    )
    db.commit()
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

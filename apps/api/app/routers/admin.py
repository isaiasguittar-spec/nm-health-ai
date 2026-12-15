import secrets
import string
import uuid
from datetime import time
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import (
    AuthContext,
    generate_totp_secret,
    hash_password,
    require_super_admin,
    verify_password,
)
from app.core.database import get_db
from app.core.security import record_audit
from app.models.domain import Appointment, AuditLog, Clinic, DoctorSchedule, Patient, User, WhatsAppChannel
from app.schemas.api import (
    AdminAuditLogOut,
    AdminClinicSummaryOut,
    AdminClinicUpdateIn,
    AdminResetPasswordIn,
    AdminResetPasswordOut,
    AdminTeamMemberCreateIn,
    AdminTeamMemberOut,
    ChangeOwnPasswordIn,
    ClinicRegisterIn,
    SuperAdminCreateIn,
    SuperAdminOut,
    SuperAdminUpdateIn,
    TeamMemberUpdateIn,
)
from app.services.billing import calculate_clinic_billing
from app.services.platform_settings import encrypt_secret

router = APIRouter(prefix="/api/admin", tags=["Super Admin Network Machine"])


def _build_clinic_summary(db: Session, clinic: Clinic) -> AdminClinicSummaryOut:
    owner = db.scalar(
        select(User).where(User.clinic_id == clinic.id, User.role == "owner").limit(1)
    )
    channel = db.scalar(
        select(WhatsAppChannel).where(WhatsAppChannel.clinic_id == clinic.id).limit(1)
    )
    docs_count = (
        db.scalar(
            select(func.count(User.id)).where(
                User.clinic_id == clinic.id, User.role.in_(["owner", "doctor"]), User.active.is_(True)
            )
        )
        or 0
    )
    pts_count = (
        db.scalar(select(func.count(Patient.id)).where(Patient.clinic_id == clinic.id)) or 0
    )
    appts_count = (
        db.scalar(
            select(func.count(Appointment.id)).where(
                Appointment.clinic_id == clinic.id, Appointment.status != "cancelled"
            )
        )
        or 0
    )
    billing = calculate_clinic_billing(clinic.plan_tier, docs_count)
    return AdminClinicSummaryOut(
        id=clinic.id,
        name=clinic.name,
        specialty_focus=clinic.specialty_focus,
        plan_tier=billing["plan_tier"],
        plan_label=billing["plan_label"],
        included_doctors=billing["included_doctors"],
        extra_doctors_count=billing["extra_doctors_count"],
        unit_extra_doctor_brl=billing["extra_doctor_price_brl"],
        monthly_total_brl=billing["monthly_total_brl"],
        whatsapp_phone_display=clinic.whatsapp_phone_display,
        whatsapp_phone_number_id=channel.phone_number_id if channel else None,
        whatsapp_has_custom_token=bool(channel and channel.access_token),
        owner_name=owner.full_name if owner else None,
        owner_email=owner.email if owner else None,
        owner_crm=owner.crm if owner else None,
        active=clinic.active,
        doctors_count=docs_count,
        patients_count=pts_count,
        appointments_count=appts_count,
        created_at=clinic.created_at,
    )


@router.get("/clinics", response_model=List[AdminClinicSummaryOut])
def list_all_clinics(
    auth: AuthContext = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """List all SaaS client clinics with aggregate metrics only (zero clinical data / zero PII)."""
    clinics = db.scalars(select(Clinic).order_by(Clinic.created_at.desc())).all()
    return [_build_clinic_summary(db, c) for c in clinics]


@router.post("/clinics", response_model=AdminClinicSummaryOut)
def create_client_clinic(
    payload: ClinicRegisterIn,
    auth: AuthContext = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Onboard a new paying client clinic from the Network Machine Super Admin console."""
    email_clean = payload.owner_email.strip().lower()
    if db.scalar(select(User).where(User.email == email_clean)):
        raise HTTPException(status_code=409, detail="JÃ¡ existe um usuÃ¡rio cadastrado com este e-mail.")

    clinic = Clinic(
        name=payload.clinic_name.strip(),
        specialty_focus=payload.specialty_focus.strip(),
        plan_tier=payload.plan_tier.strip() or "clinica",
        whatsapp_phone_display=payload.whatsapp_phone_display.strip(),
        active=True,
    )
    db.add(clinic)
    db.flush()

    owner = User(
        clinic_id=clinic.id,
        full_name=payload.owner_full_name.strip(),
        email=email_clean,
        password_hash=hash_password(payload.owner_password),
        mfa_secret=generate_totp_secret(),
        role="owner",
        specialty=payload.owner_specialty.strip(),
        crm=payload.owner_crm.strip(),
        mfa_enabled=True,
    )
    db.add(owner)
    db.flush()

    for weekday in range(0, 5):
        db.add(
            DoctorSchedule(
                clinic_id=clinic.id,
                doctor_id=owner.id,
                weekday=weekday,
                start_time=time(8, 0),
                end_time=time(18, 0),
                slot_duration_min=30,
                active=True,
            )
        )

    custom_pn_id = (payload.whatsapp_phone_number_id or "").strip()
    if custom_pn_id and db.scalar(select(WhatsAppChannel).where(WhatsAppChannel.phone_number_id == custom_pn_id)):
        raise HTTPException(status_code=409, detail="Este Meta Phone Number ID já está vinculado a outra clínica.")
    db.add(
        WhatsAppChannel(
            clinic_id=clinic.id,
            phone_number_id=custom_pn_id or f"waba-{uuid.uuid4().hex[:12]}",
            display_phone=clinic.whatsapp_phone_display,
            default_doctor_id=None,
            active=True,
        )
    )

    record_audit(
        db,
        clinic_id=clinic.id,
        actor_type="super_admin",
        actor_id=auth.user.id,
        action="admin_create_clinic",
        resource_type="clinic",
        resource_id=clinic.id,
    )
    db.commit()
    return _build_clinic_summary(db, clinic)


@router.get("/clinics/{clinic_id}/team", response_model=List[AdminTeamMemberOut])
def list_clinic_team(
    clinic_id: str,
    auth: AuthContext = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """List doctors and secretaries of a client clinic (non-clinical administrative accounts only)."""
    clinic = db.get(Clinic, clinic_id)
    if not clinic:
        raise HTTPException(status_code=404, detail="ClÃ­nica nÃ£o encontrada.")
    users = db.scalars(
        select(User)
        .where(User.clinic_id == clinic.id, User.role.in_(["owner", "doctor", "secretary"]))
        .order_by(User.active.desc(), User.role.asc(), User.full_name.asc())
    ).all()
    return [
        AdminTeamMemberOut(
            id=u.id,
            clinic_id=u.clinic_id,
            full_name=u.full_name,
            email=u.email,
            role=u.role,
            specialty=u.specialty,
            crm=u.crm,
            active=bool(u.active),
        )
        for u in users
    ]


@router.post("/clinics/{clinic_id}/team", response_model=AdminTeamMemberOut)
def add_clinic_team_member(
    clinic_id: str,
    payload: AdminTeamMemberCreateIn,
    auth: AuthContext = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Add an additional doctor (auto-updates MRR) or secretary (no extra charge) to a client clinic from /admin."""
    clinic = db.get(Clinic, clinic_id)
    if not clinic:
        raise HTTPException(status_code=404, detail="ClÃ­nica nÃ£o encontrada.")

    role_clean = payload.role.strip().lower()
    if role_clean not in ("doctor", "secretary"):
        raise HTTPException(status_code=400, detail="Perfil deve ser 'doctor' ou 'secretary'.")

    email_clean = payload.email.strip().lower()
    if db.scalar(select(User).where(User.email == email_clean)):
        raise HTTPException(status_code=409, detail="JÃ¡ existe um usuÃ¡rio cadastrado com este e-mail.")

    if role_clean == "doctor" and (not payload.crm or len(payload.crm.strip()) < 4):
        raise HTTPException(status_code=400, detail="Informe o CRM/UF do mÃ©dico.")

    new_user = User(
        clinic_id=clinic.id,
        full_name=payload.full_name.strip(),
        email=email_clean,
        password_hash=hash_password(payload.password),
        mfa_secret=generate_totp_secret(),
        role=role_clean,
        specialty=(payload.specialty or ("RecepÃ§Ã£o" if role_clean == "secretary" else "ClÃ­nica MÃ©dica")).strip(),
        crm=payload.crm.strip() if (role_clean == "doctor" and payload.crm) else None,
        mfa_enabled=True,
    )
    db.add(new_user)
    db.flush()

    if role_clean == "doctor":
        for weekday in range(0, 5):
            db.add(
                DoctorSchedule(
                    clinic_id=clinic.id,
                    doctor_id=new_user.id,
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
                raise HTTPException(status_code=409, detail="Este phone_number_id jÃ¡ estÃ¡ vinculado a outro canal.")
            db.add(
                WhatsAppChannel(
                    clinic_id=clinic.id,
                    phone_number_id=pn_id,
                    display_phone=f"Canal dedicado â€” {new_user.full_name}",
                    default_doctor_id=new_user.id,
                    active=True,
                )
            )

    record_audit(
        db,
        clinic_id=clinic.id,
        actor_type="super_admin",
        actor_id=auth.user.id,
        action=f"admin_add_team_{role_clean}",
        resource_type="user",
        resource_id=new_user.id,
    )
    db.commit()

    return AdminTeamMemberOut(
        id=new_user.id,
        clinic_id=new_user.clinic_id,
        full_name=new_user.full_name,
        email=new_user.email,
        role=new_user.role,
        specialty=new_user.specialty,
        crm=new_user.crm,
        active=bool(new_user.active),
        clinic_summary=_build_clinic_summary(db, clinic),
    )


@router.patch("/clinics/{clinic_id}/team/{user_id}", response_model=AdminTeamMemberOut)
def admin_update_team_member(
    clinic_id: str,
    user_id: str,
    payload: TeamMemberUpdateIn,
    auth: AuthContext = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Super Admin edits doctor/secretary profile data or activates/deactivates them (recalculating MRR & transferring patients)."""
    clinic = db.get(Clinic, clinic_id)
    if not clinic:
        raise HTTPException(status_code=404, detail="Clínica não encontrada.")

    user = db.get(User, user_id)
    if not user or user.clinic_id != clinic_id or user.role == "super_admin":
        raise HTTPException(status_code=404, detail="Profissional não encontrado nesta clínica.")

    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()

    if payload.email is not None:
        email_clean = payload.email.strip().lower()
        if email_clean != user.email:
            if db.scalar(select(User).where(User.email == email_clean, User.id != user.id)):
                raise HTTPException(status_code=409, detail="Já existe outro usuário cadastrado com este e-mail.")
            user.email = email_clean

    if payload.specialty is not None:
        user.specialty = payload.specialty.strip() or user.specialty

    if payload.crm is not None and user.role in ("owner", "doctor"):
        user.crm = payload.crm.strip() or None

    action_name = "admin_update_team_member"
    if payload.active is not None and payload.active != bool(user.active):
        if payload.active is False and user.role in ("owner", "doctor"):
            active_docs = (
                db.scalar(
                    select(func.count(User.id)).where(
                        User.clinic_id == clinic_id,
                        User.role.in_(["owner", "doctor"]),
                        User.active.is_(True),
                    )
                )
                or 0
            )
            if active_docs <= 1:
                raise HTTPException(
                    status_code=400,
                    detail="A clínica precisa manter pelo menos 1 médico ativo. Cadastre o novo médico antes de desativar este.",
                )

            if payload.transfer_patients_to_doctor_id:
                dest_doc = db.get(User, payload.transfer_patients_to_doctor_id)
                if (
                    not dest_doc
                    or dest_doc.clinic_id != clinic_id
                    or dest_doc.role not in ("owner", "doctor")
                    or not dest_doc.active
                    or dest_doc.id == user.id
                ):
                    raise HTTPException(status_code=400, detail="Médico de destino inválido para transferência de pacientes.")
                patients_to_move = db.scalars(
                    select(Patient).where(Patient.clinic_id == clinic_id, Patient.primary_doctor_id == user.id)
                ).all()
                for p in patients_to_move:
                    p.primary_doctor_id = dest_doc.id

        user.active = payload.active
        action_name = "admin_reactivate_team_member" if payload.active else "admin_deactivate_team_member"

    record_audit(
        db,
        clinic_id=clinic_id,
        actor_type="super_admin",
        actor_id=auth.user.id,
        action=action_name,
        resource_type="user",
        resource_id=user.id,
    )
    db.commit()

    return AdminTeamMemberOut(
        id=user.id,
        clinic_id=user.clinic_id,
        full_name=user.full_name,
        email=user.email,
        role=user.role,
        specialty=user.specialty,
        crm=user.crm,
        active=bool(user.active),
        clinic_summary=_build_clinic_summary(db, clinic),
    )


def _generate_temp_password() -> str:
    alphabet = string.ascii_letters + string.digits
    return "Nm@" + "".join(secrets.choice(alphabet) for _ in range(7))


@router.post("/clinics/{clinic_id}/team/{user_id}/reset-password", response_model=AdminResetPasswordOut)
def admin_reset_team_password(
    clinic_id: str,
    user_id: str,
    payload: AdminResetPasswordIn,
    auth: AuthContext = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Super Admin resets password (and/or MFA secret) for any clinic owner, doctor, or secretary."""
    user = db.get(User, user_id)
    if not user or user.clinic_id != clinic_id or user.role == "super_admin":
        raise HTTPException(status_code=404, detail="Profissional nÃ£o encontrado nesta clÃ­nica.")

    temp_pwd: Optional[str] = None
    if not payload.reset_mfa or payload.new_password:
        temp_pwd = payload.new_password.strip() if payload.new_password else _generate_temp_password()
        user.password_hash = hash_password(temp_pwd)

    if payload.reset_mfa:
        user.mfa_secret = generate_totp_secret()
        user.mfa_enrolled = False

    action_name = "admin_reset_mfa" if (payload.reset_mfa and not temp_pwd) else "admin_reset_password"
    record_audit(
        db,
        clinic_id=clinic_id,
        actor_type="super_admin",
        actor_id=auth.user.id,
        action=action_name,
        resource_type="user",
        resource_id=user.id,
    )
    db.commit()

    return AdminResetPasswordOut(
        user_id=user.id,
        full_name=user.full_name,
        email=user.email,
        role=user.role,
        temporary_password=temp_pwd,
        mfa_reset=payload.reset_mfa,
        message=(
            f"MFA de {user.full_name} redefinido com sucesso."
            if (payload.reset_mfa and not temp_pwd)
            else f"Nova senha temporÃ¡ria gerada para {user.full_name}."
        ),
    )


@router.get("/audit-logs", response_model=List[AdminAuditLogOut])
def list_platform_audit_logs(
    clinic_id: Optional[str] = None,
    limit: int = 50,
    auth: AuthContext = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Platform-wide append-only LGPD audit trail (zero PII / zero clinical text)."""
    stmt = select(AuditLog)
    if clinic_id:
        stmt = stmt.where(AuditLog.clinic_id == clinic_id)
    logs = db.scalars(stmt.order_by(AuditLog.created_at.desc()).limit(min(limit, 200))).all()

    clinic_names: dict[str, str] = {}
    out: List[AdminAuditLogOut] = []
    for l in logs:
        if l.clinic_id not in clinic_names:
            c = db.get(Clinic, l.clinic_id)
            clinic_names[l.clinic_id] = c.name if c else l.clinic_id[:8]
        out.append(
            AdminAuditLogOut(
                id=l.id,
                clinic_id=l.clinic_id,
                clinic_name=clinic_names[l.clinic_id],
                actor_type=l.actor_type,
                action=l.action,
                resource_type=l.resource_type,
                resource_id=l.resource_id,
                created_at=l.created_at,
            )
        )
    return out


# ----------------------------------------------------------------------------
# SUPER ADMIN OPERATORS MANAGEMENT (Multi-admin, backup MFA & disable defaults)
# ----------------------------------------------------------------------------
def _to_super_admin_out(u: User, current_user_id: str) -> SuperAdminOut:
    return SuperAdminOut(
        id=u.id,
        full_name=u.full_name,
        email=u.email,
        active=bool(u.active),
        mfa_enrolled=bool(u.mfa_enrolled),
        is_current_user=(u.id == current_user_id),
        created_at=u.created_at,
    )


@router.get("/admins", response_model=List[SuperAdminOut])
def list_super_admins(
    auth: AuthContext = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """List all platform Super Admin accounts."""
    admins = db.scalars(
        select(User).where(User.role == "super_admin").order_by(User.created_at.asc())
    ).all()
    return [_to_super_admin_out(u, auth.user.id) for u in admins]


@router.post("/admins", response_model=SuperAdminOut)
def create_super_admin(
    payload: SuperAdminCreateIn,
    auth: AuthContext = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Create a new Super Admin operator (enrolls MFA QR Code on first login)."""
    email_clean = payload.email.strip().lower()
    if db.scalar(select(User).where(User.email == email_clean)):
        raise HTTPException(status_code=409, detail="JÃ¡ existe um usuÃ¡rio cadastrado com este e-mail.")

    new_admin = User(
        clinic_id=auth.user.clinic_id,
        full_name=payload.full_name.strip(),
        email=email_clean,
        password_hash=hash_password(payload.password),
        mfa_secret=generate_totp_secret(),
        role="super_admin",
        specialty="GestÃ£o SaaS / Comercial",
        mfa_enabled=True,
        mfa_enrolled=False,
        active=True,
    )
    db.add(new_admin)
    db.flush()

    record_audit(
        db,
        clinic_id=auth.user.clinic_id,
        actor_type="super_admin",
        actor_id=auth.user.id,
        action="admin_create_super_admin",
        resource_type="user",
        resource_id=new_admin.id,
    )
    db.commit()
    return _to_super_admin_out(new_admin, auth.user.id)


@router.patch("/admins/{user_id}", response_model=SuperAdminOut)
def update_super_admin_status(
    user_id: str,
    payload: SuperAdminUpdateIn,
    auth: AuthContext = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Activate or deactivate another Super Admin account (safety lock prevents self-lockout)."""
    target = db.get(User, user_id)
    if not target or target.role != "super_admin":
        raise HTTPException(status_code=404, detail="Administrador nÃ£o encontrado.")

    if not payload.active:
        if target.id == auth.user.id:
            raise HTTPException(
                status_code=400,
                detail="VocÃª nÃ£o pode desativar a sua prÃ³pria conta enquanto estiver conectado nela.",
            )
        active_count = (
            db.scalar(
                select(func.count(User.id)).where(User.role == "super_admin", User.active.is_(True))
            )
            or 0
        )
        if active_count <= 1:
            raise HTTPException(
                status_code=400,
                detail="A plataforma precisa manter pelo menos 1 Super Admin ativo.",
            )

    target.active = payload.active
    record_audit(
        db,
        clinic_id=auth.user.clinic_id,
        actor_type="super_admin",
        actor_id=auth.user.id,
        action="admin_reactivate_super_admin" if payload.active else "admin_deactivate_super_admin",
        resource_type="user",
        resource_id=target.id,
    )
    db.commit()
    return _to_super_admin_out(target, auth.user.id)


@router.post("/admins/{user_id}/reset-password", response_model=AdminResetPasswordOut)
def reset_super_admin_credentials(
    user_id: str,
    payload: AdminResetPasswordIn,
    auth: AuthContext = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Reset password and/or MFA (shows new QR Code on next login) for a Super Admin account."""
    target = db.get(User, user_id)
    if not target or target.role != "super_admin":
        raise HTTPException(status_code=404, detail="Administrador nÃ£o encontrado.")

    temp_pwd: Optional[str] = None
    if not payload.reset_mfa or payload.new_password:
        temp_pwd = payload.new_password.strip() if payload.new_password else _generate_temp_password()
        target.password_hash = hash_password(temp_pwd)

    if payload.reset_mfa:
        target.mfa_secret = generate_totp_secret()
        target.mfa_enrolled = False

    action_name = (
        "admin_reset_super_admin_mfa"
        if (payload.reset_mfa and not temp_pwd)
        else "admin_reset_super_admin_password"
    )
    record_audit(
        db,
        clinic_id=auth.user.clinic_id,
        actor_type="super_admin",
        actor_id=auth.user.id,
        action=action_name,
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
            f"MFA de {target.full_name} redefinido. Um novo QR Code aparecerÃ¡ no prÃ³ximo login."
            if (payload.reset_mfa and not temp_pwd)
            else f"Nova senha temporÃ¡ria gerada para {target.full_name}."
        ),
    )


@router.post("/me/change-password")
def change_own_admin_password(
    payload: ChangeOwnPasswordIn,
    auth: AuthContext = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Allow the logged-in Super Admin to change their own password safely."""
    user = db.get(User, auth.user.id)
    if not user or not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Senha atual incorreta.")

    user.password_hash = hash_password(payload.new_password.strip())
    record_audit(
        db,
        clinic_id=auth.user.clinic_id,
        actor_type="super_admin",
        actor_id=auth.user.id,
        action="admin_change_own_password",
        resource_type="user",
        resource_id=user.id,
    )
    db.commit()
    return {"changed": True, "message": "Sua senha foi atualizada com sucesso!"}


@router.patch("/clinics/{clinic_id}", response_model=AdminClinicSummaryOut)
def update_client_clinic(
    clinic_id: str,
    payload: AdminClinicUpdateIn,
    auth: AuthContext = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Activate/suspend a client clinic or update its SaaS subscription plan."""
    clinic = db.get(Clinic, clinic_id)
    if not clinic:
        raise HTTPException(status_code=404, detail="ClÃ­nica nÃ£o encontrada.")

    if payload.active is not None:
        clinic.active = payload.active
    if payload.plan_tier and payload.plan_tier in ("essential", "professional", "premium", "clinica"):
        clinic.plan_tier = payload.plan_tier

    # Per-clinic official WhatsApp Cloud API channel configuration
    if (
        payload.whatsapp_phone_display is not None
        or payload.whatsapp_phone_number_id is not None
        or payload.whatsapp_access_token is not None
        or payload.clear_whatsapp_access_token
    ):
        channel = db.scalar(
            select(WhatsAppChannel)
            .where(WhatsAppChannel.clinic_id == clinic.id, WhatsAppChannel.default_doctor_id.is_(None))
            .limit(1)
        ) or db.scalar(select(WhatsAppChannel).where(WhatsAppChannel.clinic_id == clinic.id).limit(1))

        if payload.whatsapp_phone_display is not None and payload.whatsapp_phone_display.strip():
            clinic.whatsapp_phone_display = payload.whatsapp_phone_display.strip()
            if channel:
                channel.display_phone = clinic.whatsapp_phone_display

        if payload.whatsapp_phone_number_id is not None and payload.whatsapp_phone_number_id.strip():
            new_pn_id = payload.whatsapp_phone_number_id.strip()
            conflict = db.scalar(
                select(WhatsAppChannel).where(
                    WhatsAppChannel.phone_number_id == new_pn_id,
                    WhatsAppChannel.clinic_id != clinic.id,
                )
            )
            if conflict:
                raise HTTPException(
                    status_code=409,
                    detail="Este Meta Phone Number ID já está vinculado a outra clínica.",
                )
            if channel:
                channel.phone_number_id = new_pn_id
                channel.active = True
            else:
                channel = WhatsAppChannel(
                    clinic_id=clinic.id,
                    phone_number_id=new_pn_id,
                    display_phone=clinic.whatsapp_phone_display,
                    default_doctor_id=None,
                    active=True,
                )
                db.add(channel)
                db.flush()

        if channel:
            if payload.clear_whatsapp_access_token:
                channel.access_token = None
            elif payload.whatsapp_access_token is not None and payload.whatsapp_access_token.strip():
                channel.access_token = encrypt_secret(payload.whatsapp_access_token.strip())

    record_audit(
        db,
        clinic_id=clinic.id,
        actor_type="super_admin",
        actor_id=auth.user.id,
        action="admin_update_clinic_status",
        resource_type="clinic",
        resource_id=clinic.id,
    )
    db.commit()
    return _build_clinic_summary(db, clinic)

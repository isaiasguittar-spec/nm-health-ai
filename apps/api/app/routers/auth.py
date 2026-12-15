import hashlib

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import (
    AuthContext,
    build_otpauth_uri,
    create_jwt,
    current_totp_code,
    decode_jwt,
    get_auth_context,
    hash_password,
    verify_password,
    verify_totp_code,
)
from app.core.config import settings
from app.core.database import get_db
from app.core.security import record_audit
from app.models.domain import Clinic, User
from app.schemas.api import (
    AuthLoginIn,
    AuthLoginChallengeOut,
    AuthMfaVerifyIn,
    AuthTokenOut,
    AuthUserOut,
    ForgotPasswordIn,
    ForgotPasswordOut,
    ResetPasswordIn,
)
from app.services.seed import ensure_seed_data

router = APIRouter(prefix="/api/auth", tags=["Autenticação e MFA"])


def _user_to_out(user: User, clinic: Clinic) -> AuthUserOut:
    is_sa = user.role == "super_admin"
    is_doc = user.role in ("doctor", "owner")
    is_own = user.role == "owner"
    return AuthUserOut(
        id=user.id,
        clinic_id=clinic.id,
        clinic_name=clinic.name,
        full_name=user.full_name,
        email=user.email,
        role=user.role,
        specialty=user.specialty,
        crm=user.crm,
        mfa_enabled=user.mfa_enabled,
        is_super_admin=is_sa,
        is_owner=is_own,
        can_prescribe=is_doc,
        can_edit_exams=is_doc,
        can_manage_clinic=is_own,
        can_view_all_doctors=(user.role in ("owner", "secretary")),
    )


@router.post("/login", response_model=AuthLoginChallengeOut)
def login_step1(payload: AuthLoginIn, db: Session = Depends(get_db)):
    ensure_seed_data(db)
    user = db.scalar(select(User).where(User.email == payload.email.strip().lower()))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="E-mail ou senha inválidos.")
    if not user.active:
        raise HTTPException(
            status_code=403,
            detail="Esta conta de usuário está desativada. Entre em contato com um administrador.",
        )

    if user.role != "super_admin":
        clinic = db.get(Clinic, user.clinic_id)
        if clinic and not clinic.active:
            raise HTTPException(
                status_code=403,
                detail="O acesso desta clínica está suspenso. Entre em contato com o suporte Network Machine.",
            )

    challenge_token = create_jwt(
        {"sub": user.id, "clinic_id": user.clinic_id, "purpose": "mfa_challenge"},
        ttl_seconds=300,
    )
    dev_hint = (
        current_totp_code(user.mfa_secret)
        if (settings.app_env == "development" or settings.show_dev_mfa_hint) and user.mfa_secret
        else None
    )

    return AuthLoginChallengeOut(
        mfa_required=True,
        mfa_challenge_token=challenge_token,
        user_name=user.full_name,
        role=user.role,
        mfa_enrolled=bool(user.mfa_enrolled),
        otpauth_uri=(
            build_otpauth_uri(user.email, user.mfa_secret)
            if (user.mfa_secret and not user.mfa_enrolled)
            else None
        ),
        dev_totp_hint=dev_hint,
    )


@router.post("/verify-mfa", response_model=AuthTokenOut)
def login_step2_mfa(payload: AuthMfaVerifyIn, request: Request, db: Session = Depends(get_db)):
    ensure_seed_data(db)
    claims = decode_jwt(payload.mfa_challenge_token)
    if claims.get("purpose") != "mfa_challenge":
        raise HTTPException(status_code=401, detail="Desafio MFA inválido.")

    user = db.get(User, claims.get("sub"))
    if not user:
        raise HTTPException(status_code=401, detail="Usuário não encontrado.")
    if not user.active:
        raise HTTPException(
            status_code=403,
            detail="Esta conta de usuário está desativada. Entre em contato com um administrador.",
        )

    clinic = db.get(Clinic, user.clinic_id)
    if not clinic:
        raise HTTPException(status_code=404, detail="Clínica não encontrada.")
    if user.role != "super_admin" and not clinic.active:
        raise HTTPException(
            status_code=403,
            detail="O acesso desta clínica está suspenso. Entre em contato com o suporte Network Machine.",
        )

    if not verify_totp_code(user.mfa_secret, payload.totp_code):
        raise HTTPException(status_code=401, detail="Código MFA (6 dígitos) inválido ou expirado.")

    if not user.mfa_enrolled:
        user.mfa_enrolled = True

    access_token = create_jwt(
        {
            "sub": user.id,
            "clinic_id": clinic.id,
            "role": user.role,
            "purpose": "access",
        },
        ttl_seconds=28_800,
    )
    record_audit(
        db,
        clinic_id=clinic.id,
        actor_type="super_admin" if user.role == "super_admin" else "user",
        actor_id=user.id,
        action="login_mfa_success",
        resource_type="user",
        resource_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    return AuthTokenOut(
        access_token=access_token,
        token_type="bearer",
        user=_user_to_out(user, clinic),
    )


@router.get("/me", response_model=AuthUserOut)
def get_me(auth: AuthContext = Depends(get_auth_context)):
    return _user_to_out(auth.user, auth.clinic)


def _password_fingerprint(password_hash: str) -> str:
    return hashlib.sha256(password_hash.encode("utf-8")).hexdigest()[:16]


@router.post("/forgot-password", response_model=ForgotPasswordOut)
def forgot_password(payload: ForgotPasswordIn, request: Request, db: Session = Depends(get_db)):
    """Generate a single-use 30-minute signed password reset link (non-enumerating in production)."""
    ensure_seed_data(db)
    email_clean = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email_clean))

    dev_url = None
    if user:
        reset_token = create_jwt(
            {
                "sub": user.id,
                "clinic_id": user.clinic_id,
                "purpose": "password_reset",
                "pwd_fp": _password_fingerprint(user.password_hash),
            },
            ttl_seconds=1800,  # 30 minutes
        )
        record_audit(
            db,
            clinic_id=user.clinic_id,
            actor_type="user",
            actor_id=user.id,
            action="request_password_reset",
            resource_type="user",
            resource_id=user.id,
            ip_address=request.client.host if request.client else None,
        )
        db.commit()
        if settings.app_env == "development":
            dev_url = f"{settings.frontend_base_url.rstrip('/')}/reset-password?token={reset_token}"

    return ForgotPasswordOut(
        message=(
            "Se o e-mail estiver cadastrado, enviamos um link seguro de redefinição de senha válido por 30 minutos."
        ),
        dev_reset_url=dev_url,
    )


@router.post("/reset-password")
def confirm_reset_password(payload: ResetPasswordIn, request: Request, db: Session = Depends(get_db)):
    """Validate single-use 30-min reset token and save the user's new password."""
    ensure_seed_data(db)
    claims = decode_jwt(payload.reset_token)
    if claims.get("purpose") != "password_reset":
        raise HTTPException(status_code=400, detail="Link de redefinição inválido.")

    user = db.get(User, claims.get("sub"))
    if not user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado.")

    if claims.get("pwd_fp") != _password_fingerprint(user.password_hash):
        raise HTTPException(status_code=400, detail="Este link de redefinição já foi utilizado ou expirou.")

    user.password_hash = hash_password(payload.new_password)
    record_audit(
        db,
        clinic_id=user.clinic_id,
        actor_type="user",
        actor_id=user.id,
        action="self_reset_password_success",
        resource_type="user",
        resource_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {"reset": True, "message": "Senha redefinida com sucesso! Você já pode entrar com a nova senha."}

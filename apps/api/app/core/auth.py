import base64
import hashlib
import hmac
import json
import secrets
import struct
import time
from typing import Any, Dict, Optional

from fastapi import Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db, set_tenant_rls_context
from app.models.domain import Clinic, User
from app.services.seed import ensure_seed_data


# ----------------------------------------------------------------------------
# Salted PBKDF2-HMAC-SHA256 password hashing (zero native C deps)
# ----------------------------------------------------------------------------
def hash_password(plain: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", plain.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${salt}${dk.hex()}"


def verify_password(plain: str, stored: str) -> bool:
    try:
        scheme, salt, expected_hex = stored.split("$", 2)
        if scheme != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", plain.encode("utf-8"), salt.encode("utf-8"), 120_000)
        return hmac.compare_digest(dk.hex(), expected_hex)
    except ValueError:
        return False


# ----------------------------------------------------------------------------
# RFC 6238 TOTP MFA (Google Authenticator / Authy compatible)
# ----------------------------------------------------------------------------
def generate_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _hotp(secret_b32: str, counter: int, digits: int = 6) -> str:
    padded = secret_b32.upper() + "=" * ((8 - len(secret_b32) % 8) % 8)
    key = base64.b32decode(padded, casefold=True)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(code_int % (10**digits)).zfill(digits)


def current_totp_code(secret_b32: str, step: int = 30) -> str:
    return _hotp(secret_b32, int(time.time() // step))


def verify_totp_code(secret_b32: str, code: str, step: int = 30, window: int = 1) -> bool:
    cleaned = "".join(ch for ch in code if ch.isdigit())
    if len(cleaned) != 6:
        return False
    now_counter = int(time.time() // step)
    for drift in range(-window, window + 1):
        if hmac.compare_digest(_hotp(secret_b32, now_counter + drift), cleaned):
            return True
    return False


def build_otpauth_uri(email: str, secret_b32: str, issuer: str = "NM Health AI") -> str:
    return f"otpauth://totp/{issuer}:{email}?secret={secret_b32}&issuer={issuer}&algorithm=SHA1&digits=6&period=30"


# ----------------------------------------------------------------------------
# Lightweight HS256 JWT (short-lived access token + MFA challenge token)
# ----------------------------------------------------------------------------
def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * ((4 - len(data) % 4) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


def create_jwt(payload: Dict[str, Any], ttl_seconds: int = 28_800) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    body = {**payload, "iat": int(time.time()), "exp": int(time.time()) + ttl_seconds}
    seg_header = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    seg_body = _b64url_encode(json.dumps(body, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{seg_header}.{seg_body}".encode("ascii")
    sig = hmac.new(settings.app_secret_key.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{seg_header}.{seg_body}.{_b64url_encode(sig)}"


def decode_jwt(token: str) -> Dict[str, Any]:
    try:
        seg_header, seg_body, seg_sig = token.split(".", 2)
        signing_input = f"{seg_header}.{seg_body}".encode("ascii")
        expected = hmac.new(settings.app_secret_key.encode("utf-8"), signing_input, hashlib.sha256).digest()
        provided = _b64url_decode(seg_sig)
        if not hmac.compare_digest(expected, provided):
            raise HTTPException(status_code=401, detail="Token inválido.")
        payload = json.loads(_b64url_decode(seg_body).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise HTTPException(status_code=401, detail="Sessão expirada. Faça login novamente.")
        return payload
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=401, detail="Token malformado.")


class AuthContext:
    def __init__(self, clinic: Clinic, user: User, doctor: User):
        self.clinic = clinic
        self.user = user
        self.doctor = doctor  # Primary clinic doctor for scheduling/whatsapp operations

    @property
    def is_super_admin(self) -> bool:
        return self.user.role == "super_admin"

    @property
    def is_owner(self) -> bool:
        return self.user.role == "owner"

    @property
    def is_doctor(self) -> bool:
        return self.user.role in ("doctor", "owner")

    @property
    def is_restricted_doctor(self) -> bool:
        """Non-owner doctor: strictly isolated to own patients, schedule, and follow-ups."""
        return self.user.role == "doctor"


def _extract_bearer_token(request: Request, access_token: Optional[str] = None) -> Optional[str]:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header.split(" ", 1)[1].strip()
    if access_token:
        return access_token.strip()
    return None


def get_auth_context(
    request: Request,
    access_token: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> AuthContext:
    """
    Resolve authenticated user & apply PostgreSQL RLS context.
    Requires valid Bearer JWT (or ?access_token= for browser PDF iframe downloads).
    """
    clinic, primary_doctor = ensure_seed_data(db)
    token = _extract_bearer_token(request, access_token)
    if not token:
        raise HTTPException(status_code=401, detail="Autenticação obrigatória. Faça login com MFA.")

    payload = decode_jwt(token)
    if payload.get("purpose") != "access":
        raise HTTPException(status_code=401, detail="Token não autorizado para acesso.")

    user = db.get(User, payload.get("sub"))
    if not user or user.clinic_id != payload.get("clinic_id"):
        raise HTTPException(status_code=401, detail="Usuário não encontrado ou inativo.")
    if not user.active:
        raise HTTPException(status_code=403, detail="Esta conta de usuário foi desativada.")

    user_clinic = db.get(Clinic, user.clinic_id) or clinic
    if user.role != "super_admin" and not user_clinic.active:
        raise HTTPException(
            status_code=403,
            detail="O acesso desta clínica está suspenso. Entre em contato com o suporte Network Machine.",
        )
    set_tenant_rls_context(db, user_clinic.id)

    doctor = (
        user
        if user.role in ("doctor", "owner")
        else (
            db.scalar(
                select(User)
                .where(User.clinic_id == user_clinic.id, User.role.in_(["doctor", "owner"]), User.active.is_(True))
                .limit(1)
            )
            or primary_doctor
        )
    )
    return AuthContext(clinic=user_clinic, user=user, doctor=doctor)


def require_doctor(auth: AuthContext = Depends(get_auth_context)) -> AuthContext:
    """RBAC guard: restricts clinical prescriptions & exam edits strictly to doctors."""
    if not auth.is_doctor:
        raise HTTPException(
            status_code=403,
            detail="Acesso restrito a médicos habilitados (RBAC / LGPD).",
        )
    return auth


def require_owner(auth: AuthContext = Depends(get_auth_context)) -> AuthContext:
    """RBAC guard: restricts clinic team management & API integrations to clinic owners."""
    if not auth.is_owner:
        raise HTTPException(
            status_code=403,
            detail="Acesso restrito ao diretor/administrador da clínica.",
        )
    return auth


def require_super_admin(auth: AuthContext = Depends(get_auth_context)) -> AuthContext:
    """RBAC guard: exclusive to Network Machine platform SaaS administrators."""
    if not auth.is_super_admin:
        raise HTTPException(
            status_code=403,
            detail="Acesso restrito ao Painel Gestor Network Machine (Super Admin).",
        )
    return auth


def require_clinic_member(auth: AuthContext = Depends(get_auth_context)) -> AuthContext:
    """LGPD guard: blocks platform super_admin from accessing clinic patients/schedules."""
    if auth.is_super_admin:
        raise HTTPException(
            status_code=403,
            detail="Super Admin da plataforma não possui acesso a pacientes, agendas ou dados clínicos das clínicas (LGPD).",
        )
    return auth


def check_patient_access(db: Session, auth: AuthContext, patient_id: str) -> None:
    """Enforce strict clinic + per-doctor isolation + block super_admin from clinical records (CFM/LGPD)."""
    from app.models.domain import Appointment, Patient

    if auth.is_super_admin:
        raise HTTPException(
            status_code=403,
            detail="Super Admin da plataforma não possui acesso a prontuários ou dados clínicos de pacientes (LGPD).",
        )

    patient = db.get(Patient, patient_id)
    if not patient or patient.clinic_id != auth.clinic.id:
        raise HTTPException(status_code=404, detail="Paciente não encontrado.")

    if auth.is_restricted_doctor:
        owns_primary = patient.primary_doctor_id == auth.user.id
        has_appt = db.scalar(
            select(Appointment.id).where(
                Appointment.clinic_id == auth.clinic.id,
                Appointment.patient_id == patient.id,
                Appointment.doctor_id == auth.user.id,
            ).limit(1)
        )
        if not owns_primary and not has_appt:
            raise HTTPException(
                status_code=403,
                detail="Acesso restrito: este paciente pertence a outro médico da clínica (sigilo médico / LGPD).",
            )

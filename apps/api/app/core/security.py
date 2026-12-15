import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.domain import AuditLog

logger = logging.getLogger("nm_health.audit")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def generate_secure_token() -> tuple[str, str]:
    """Return (raw_token, sha256_hash). Only the hash is stored in the database."""
    raw = secrets.token_urlsafe(32)
    hashed = hash_token(raw)
    return raw, hashed


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def hmac_lookup_hash(value: str) -> str:
    """Blind index for exact CPF lookup without exposing raw value."""
    normalized = "".join(ch for ch in value if ch.isdigit())
    return hmac.new(
        settings.app_secret_key.encode("utf-8"),
        normalized.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_meta_signature(raw_body: bytes, signature_header: Optional[str]) -> bool:
    """Verify X-Hub-Signature-256 sent by Meta WhatsApp Cloud API."""
    if not settings.meta_app_secret:
        return settings.whatsapp_mode == "simulator"
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(
        settings.meta_app_secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    provided = signature_header.split("=", 1)[1]
    return hmac.compare_digest(expected, provided)


def record_audit(
    db: Session,
    *,
    clinic_id: str,
    actor_type: str,
    actor_id: str,
    action: str,
    resource_type: str,
    resource_id: str,
    ip_address: Optional[str] = None,
) -> AuditLog:
    """Append-only audit trail. Zero PII / zero clinical text logged to stdout."""
    entry = AuditLog(
        clinic_id=clinic_id,
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_address=ip_address,
    )
    db.add(entry)
    logger.info(
        "audit action=%s clinic_id=%s actor_type=%s resource_type=%s resource_id=%s",
        action,
        clinic_id,
        actor_type,
        resource_type,
        resource_id,
    )
    return entry

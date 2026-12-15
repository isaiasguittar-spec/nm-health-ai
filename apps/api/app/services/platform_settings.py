"""Persistent encrypted storage for global platform settings (Gemini & Meta Cloud API) and per-clinic WABA tokens."""

import base64
import hashlib
import hmac
import secrets
from typing import Dict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.domain import PlatformSetting

SECRET_SETTING_KEYS = {"gemini_api_key", "meta_access_token", "meta_app_secret"}
MANAGED_SETTING_KEYS = {
    "ai_provider",
    "gemini_model",
    "gemini_api_key",
    "whatsapp_mode",
    "meta_phone_number_id",
    "meta_access_token",
    "meta_app_secret",
    "meta_verify_token",
}
_ENC_PREFIX = "enc:v1:"


def _keystream(key_bytes: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hashlib.sha256(key_bytes + nonce + counter.to_bytes(4, "big")).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def encrypt_secret(plain: str) -> str:
    """Encrypt secret text at rest using APP_SECRET_KEY (authenticated SHA-256 stream + HMAC)."""
    if not plain:
        return ""
    if plain.startswith(_ENC_PREFIX):
        return plain
    key = hashlib.sha256(settings.app_secret_key.encode("utf-8")).digest()
    nonce = secrets.token_bytes(16)
    pt = plain.encode("utf-8")
    ks = _keystream(key, nonce, len(pt))
    ct = bytes(a ^ b for a, b in zip(pt, ks))
    tag = hmac.new(key, nonce + ct, hashlib.sha256).digest()[:16]
    token = base64.urlsafe_b64encode(nonce + tag + ct).decode("ascii")
    return _ENC_PREFIX + token


def decrypt_secret(stored: str | None) -> str:
    """Decrypt secret stored with encrypt_secret (falls back cleanly if plaintext)."""
    if not stored:
        return ""
    if not stored.startswith(_ENC_PREFIX):
        return stored
    try:
        raw = base64.urlsafe_b64decode(stored[len(_ENC_PREFIX) :].encode("ascii"))
        nonce, tag, ct = raw[:16], raw[16:32], raw[32:]
        key = hashlib.sha256(settings.app_secret_key.encode("utf-8")).digest()
        expected = hmac.new(key, nonce + ct, hashlib.sha256).digest()[:16]
        if not hmac.compare_digest(tag, expected):
            return ""
        ks = _keystream(key, nonce, len(ct))
        pt = bytes(a ^ b for a, b in zip(ct, ks))
        return pt.decode("utf-8")
    except Exception:
        return ""


def load_platform_settings_into_runtime(db: Session) -> None:
    """Apply persisted PlatformSetting rows onto runtime `settings` on API startup."""
    rows = db.scalars(select(PlatformSetting)).all()
    for row in rows:
        if row.key not in MANAGED_SETTING_KEYS:
            continue
        val = decrypt_secret(row.value) if row.key in SECRET_SETTING_KEYS else row.value
        if val != "":
            setattr(settings, row.key, val)


def persist_platform_settings(db: Session, updates: Dict[str, str]) -> None:
    """Upsert managed platform settings in DB (encrypting secrets) and update runtime `settings`."""
    for key, raw_val in updates.items():
        if key not in MANAGED_SETTING_KEYS:
            continue
        clean_val = raw_val.strip()
        setattr(settings, key, clean_val)
        stored_val = encrypt_secret(clean_val) if key in SECRET_SETTING_KEYS else clean_val
        existing = db.get(PlatformSetting, key)
        if existing:
            existing.value = stored_val
        else:
            db.add(PlatformSetting(key=key, value=stored_val))
    db.flush()

from __future__ import annotations
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from passlib.context import CryptContext

from .config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# ---- PIN hashing (bcrypt/argon2, per NFR §8) ----
def hash_pin(pin: str) -> str:
    return pwd_context.hash(pin)


def verify_pin(pin: str, pin_hash: str) -> bool:
    if not pin_hash:
        return False
    return pwd_context.verify(pin, pin_hash)


# ---- OTP ----
def generate_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def send_sms(phone: str, message: str) -> None:
    """Dev stub. In production wire MSG91/Twilio here."""
    print(f"[SMS -> {phone}] {message}")


# ---- JWT ----
def _encode(payload: dict, minutes: int | None = None, days: int | None = None) -> str:
    now = datetime.now(timezone.utc)
    exp = now + (timedelta(minutes=minutes) if minutes else timedelta(days=days or 0))
    payload = {**payload, "iat": now, "exp": exp}
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def create_access_token(user_id: str, clinic_id: str, role: str, role_level: int) -> str:
    return _encode(
        {"sub": user_id, "clinic_id": clinic_id, "role": role, "role_level": role_level,
         "type": "access"},
        minutes=settings.access_token_minutes,
    )


def create_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])


def create_otp_proof(phone: str, purpose: str) -> str:
    """Short-lived proof that `phone` verified an OTP for `purpose`."""
    return _encode({"phone": phone, "purpose": purpose, "type": "otp_proof"}, minutes=10)


def verify_otp_proof(token: str, phone: str, purpose: str) -> bool:
    try:
        p = decode_token(token)
    except Exception:
        return False
    return (
        p.get("type") == "otp_proof"
        and p.get("phone") == phone
        and p.get("purpose") == purpose
    )

from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import Clinic, OtpCode, RefreshToken, RolePermission, User
from ..permissions import default_permissions_rows
from ..ratelimit import credential_limiter, otp_send_limiter
from ..schemas import (
    ClinicChoice,
    ClinicRegister,
    LoginRequest,
    OtpSend,
    OtpVerify,
    PinSet,
    RefreshRequest,
    TokenPair,
    UserOut,
)
from ..security import (
    create_access_token,
    create_otp_proof,
    create_refresh_token,
    decode_token,
    generate_otp,
    hash_otp,
    hash_pin,
    hash_token,
    send_sms,
    verify_otp_proof,
    verify_pin,
)

router = APIRouter(prefix="/v1/auth", tags=["auth"])

MAX_PIN_ATTEMPTS = 5
LOCKOUT_MINUTES = 15


def _now():
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    """SQLite returns naive datetimes; treat stored values as UTC."""
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _resolve_user_by_phone(
    db: Session, phone: str, clinic_id: Optional[str], *, active_only: bool
) -> User:
    """Find the single account for a phone number across all clinics.

    Phone is only unique *per clinic* (§5.2), so the same person can hold an
    account in several clinics. Without a clinic_id we must not silently pick
    the first row — that would let clinic B's staff authenticate against clinic
    A's account. Instead ask the caller to choose (§3.3).
    """
    stmt = select(User).where(User.phone == phone)
    if active_only:
        stmt = stmt.where(User.is_active.is_(True))
    if clinic_id:
        stmt = stmt.where(User.clinic_id == clinic_id)
    users = db.scalars(stmt).all()

    if not users:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid phone or PIN")
    if len(users) > 1:
        choices = []
        for u in users:
            clinic = db.get(Clinic, u.clinic_id)
            choices.append(ClinicChoice(
                clinic_id=u.clinic_id,
                clinic_name=clinic.name if clinic else "Unknown clinic",
                role=u.role,
            ).model_dump())
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"message": "This number belongs to more than one clinic. Pick one.",
             "clinics": choices},
        )
    return users[0]


@router.post("/clinics-for-phone", dependencies=[Depends(credential_limiter)])
def clinics_for_phone(payload: OtpSend, db: Session = Depends(get_db)):
    """Lets the login screen show a clinic picker before asking for the PIN."""
    users = db.scalars(
        select(User).where(User.phone == payload.phone, User.is_active.is_(True))
    ).all()
    out = []
    for u in users:
        clinic = db.get(Clinic, u.clinic_id)
        out.append(ClinicChoice(
            clinic_id=u.clinic_id,
            clinic_name=clinic.name if clinic else "Unknown clinic",
            role=u.role,
        ))
    return {"clinics": out}


def _issue_tokens(db: Session, user: User) -> TokenPair:
    access = create_access_token(user.id, user.clinic_id, user.role, user.role_level)
    raw_refresh = create_refresh_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(raw_refresh),
            expires_at=_now() + timedelta(days=settings.refresh_token_days),
        )
    )
    user.last_login_at = _now()
    user.failed_pin_attempts = 0
    user.locked_until = None
    db.commit()
    db.refresh(user)
    return TokenPair(access_token=access, refresh_token=raw_refresh, user=UserOut.model_validate(user))


@router.post("/register-clinic", status_code=201)
def register_clinic(payload: ClinicRegister, db: Session = Depends(get_db)):
    clinic = Clinic(
        name=payload.name,
        address=payload.address,
        city=payload.city,
        state=payload.state,
        pincode=payload.pincode,
        phone=payload.phone,
        email=payload.email,
        registration_no=payload.registration_no,
        case_prefix=payload.case_prefix.upper(),
    )
    db.add(clinic)
    db.flush()

    # seed per-clinic permission matrix
    for role, perm, allowed in default_permissions_rows(clinic.id):
        db.add(RolePermission(clinic_id=clinic.id, role=role, permission=perm, allowed=allowed))

    exists = db.scalar(
        select(User).where(User.clinic_id == clinic.id, User.phone == payload.doctor_phone)
    )
    if exists:
        raise HTTPException(status.HTTP_409_CONFLICT, "Doctor phone already registered")

    doctor = User(
        clinic_id=clinic.id,
        phone=payload.doctor_phone,
        email=payload.doctor_email,
        name=payload.doctor_name,
        role="main_doctor",
        role_level=1,
        qualification=payload.qualification,
        council_reg_no=payload.council_reg_no,
        specialization=payload.specialization,
    )
    db.add(doctor)
    db.commit()
    return {
        "clinic_id": clinic.id,
        "doctor_id": doctor.id,
        "next": "Verify OTP for the doctor phone, then set a PIN.",
    }


@router.post("/otp/send", dependencies=[Depends(otp_send_limiter)])
def otp_send(payload: OtpSend, db: Session = Depends(get_db)):
    code = generate_otp()
    db.add(
        OtpCode(
            phone=payload.phone,
            code_hash=hash_otp(code),
            purpose=payload.purpose,
            expires_at=_now() + timedelta(minutes=5),
        )
    )
    db.commit()
    send_sms(payload.phone, f"Your HomeoClinic code is {code} (valid 5 min).")
    resp = {"sent": True}
    if settings.otp_dev_mode:
        resp["dev_code"] = code  # convenience for local testing only
    return resp


@router.post("/otp/verify", dependencies=[Depends(credential_limiter)])
def otp_verify(payload: OtpVerify, db: Session = Depends(get_db)):
    otp = db.scalar(
        select(OtpCode)
        .where(
            OtpCode.phone == payload.phone,
            OtpCode.purpose == payload.purpose,
            OtpCode.used.is_(False),
        )
        .order_by(OtpCode.created_at.desc())
    )
    if not otp or _aware(otp.expires_at) < _now():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No valid OTP; request a new one")
    if otp.attempts >= 5:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts")
    if otp.code_hash != hash_otp(payload.code):
        otp.attempts += 1
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Incorrect code")
    otp.used = True
    db.commit()
    return {"verified": True, "otp_token": create_otp_proof(payload.phone, payload.purpose)}


@router.post("/pin/set", dependencies=[Depends(credential_limiter)])
def pin_set(payload: PinSet, db: Session = Depends(get_db)):
    if not verify_otp_proof(payload.otp_token, payload.phone, "register") and not verify_otp_proof(
        payload.otp_token, payload.phone, "reset"
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "OTP proof invalid or expired")
    user = _resolve_user_by_phone(db, payload.phone, payload.clinic_id, active_only=False)
    user.pin_hash = hash_pin(payload.pin)
    db.commit()
    return _issue_tokens(db, user)


@router.post("/login", response_model=TokenPair, dependencies=[Depends(credential_limiter)])
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = _resolve_user_by_phone(db, payload.phone, payload.clinic_id, active_only=True)
    if not user.pin_hash:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid phone or PIN")
    if user.locked_until and _aware(user.locked_until) > _now():
        raise HTTPException(status.HTTP_423_LOCKED, "Account locked; try again later")
    if not verify_pin(payload.pin, user.pin_hash):
        user.failed_pin_attempts += 1
        if user.failed_pin_attempts >= MAX_PIN_ATTEMPTS:
            user.locked_until = _now() + timedelta(minutes=LOCKOUT_MINUTES)
            user.failed_pin_attempts = 0
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid phone or PIN")
    return _issue_tokens(db, user)


@router.post("/refresh", response_model=TokenPair)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)):
    row = db.scalar(
        select(RefreshToken).where(
            RefreshToken.token_hash == hash_token(payload.refresh_token),
            RefreshToken.revoked.is_(False),
        )
    )
    if not row or _aware(row.expires_at) < _now():
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired refresh token")
    user = db.get(User, row.user_id)
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User inactive")
    row.revoked = True  # rotate
    db.commit()
    return _issue_tokens(db, user)

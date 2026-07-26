import secrets

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require
from ..models import RolePermission, User
from ..permissions import ASSIGNABLE_ROLES, ROLES
from ..schemas import StaffAcceptInvite, StaffInvite, StaffOption, StaffUpdate, UserOut
from ..security import hash_pin, send_sms, verify_otp_proof

router = APIRouter(prefix="/v1", tags=["staff"])


@router.get("/staff", response_model=list[UserOut])
def list_staff(user: User = Depends(require("staff.manage")), db: Session = Depends(get_db)):
    """Full roster, including contact details — staff managers only (§2 matrix)."""
    rows = db.scalars(select(User).where(User.clinic_id == user.clinic_id)).all()
    return rows


@router.get("/staff/assignable", response_model=list[StaffOption])
def list_assignable_staff(
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """Names only, for the "assign a doctor / telecaller" drop-downs. Every role
    needs this, but nobody outside staff.manage needs colleagues' phone or email.
    """
    rows = db.scalars(
        select(User).where(User.clinic_id == user.clinic_id, User.is_active.is_(True))
        .order_by(User.name)
    ).all()
    return [r for r in rows if r.pin_hash is not None]


@router.post("/staff/invite", status_code=201)
def invite_staff(
    payload: StaffInvite,
    actor: User = Depends(require("staff.manage")),
    db: Session = Depends(get_db),
):
    if payload.role not in ASSIGNABLE_ROLES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"role must be one of {ASSIGNABLE_ROLES}")
    exists = db.scalar(
        select(User).where(User.clinic_id == actor.clinic_id, User.phone == payload.phone)
    )
    if exists:
        raise HTTPException(status.HTTP_409_CONFLICT, "Phone already in this clinic")
    code = f"{secrets.randbelow(1_000_000):06d}"
    member = User(
        clinic_id=actor.clinic_id,
        phone=payload.phone,
        email=payload.email,
        name=payload.name,
        role=payload.role,
        role_level=ROLES[payload.role],
        specialization=payload.specialization,
        qualification=payload.qualification,
        invited_by=actor.id,
        invite_code=code,
        is_active=False,
    )
    db.add(member)
    db.commit()
    send_sms(payload.phone, f"You're invited to the clinic. Invite code: {code}")
    resp = {"staff_id": member.id, "invited": True}
    resp["dev_invite_code"] = code  # dev convenience
    return resp


@router.post("/staff/accept-invite")
def accept_invite(payload: StaffAcceptInvite, db: Session = Depends(get_db)):
    # Phone is unique per clinic, not globally, so match on the invite code too —
    # that is what identifies *which* clinic's pending invite is being accepted.
    stmt = select(User).where(
        User.phone == payload.phone, User.invite_code == payload.invite_code
    )
    if payload.clinic_id:
        stmt = stmt.where(User.clinic_id == payload.clinic_id)
    candidates = db.scalars(stmt).all()
    if not candidates:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid invite")
    if len(candidates) > 1:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This invite code matches more than one clinic; pass clinic_id.",
        )
    member = candidates[0]
    if not verify_otp_proof(payload.otp_token, payload.phone, "invite"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "OTP proof invalid or expired")
    member.pin_hash = hash_pin(payload.pin)
    member.is_active = True
    member.invite_code = None
    db.commit()
    return {"activated": True, "user": UserOut.model_validate(member)}


@router.patch("/staff/{staff_id}", response_model=UserOut)
def update_staff(
    staff_id: str,
    payload: StaffUpdate,
    actor: User = Depends(require("staff.manage")),
    db: Session = Depends(get_db),
):
    member = db.get(User, staff_id)
    if not member or member.clinic_id != actor.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Staff not found")
    if member.role == "main_doctor":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot modify the main doctor")
    if payload.role is not None:
        if payload.role not in ASSIGNABLE_ROLES:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid role")
        member.role = payload.role
        member.role_level = ROLES[payload.role]
    if payload.is_active is not None:
        member.is_active = payload.is_active
    if payload.specialization is not None:
        member.specialization = payload.specialization
    db.commit()
    db.refresh(member)
    return member


# ---- permission editor (main doctor) ----
@router.get("/roles/permissions")
def get_permissions(
    actor: User = Depends(require("staff.manage")), db: Session = Depends(get_db)
):
    rows = db.scalars(
        select(RolePermission).where(RolePermission.clinic_id == actor.clinic_id)
    ).all()
    out: dict[str, dict[str, bool]] = {}
    for r in rows:
        out.setdefault(r.role, {})[r.permission] = r.allowed
    return out


@router.put("/roles/permissions")
def set_permissions(
    updates: list[dict],
    actor: User = Depends(require("staff.manage")),
    db: Session = Depends(get_db),
):
    """Body: [{role, permission, allowed}, ...]"""
    for u in updates:
        row = db.scalar(
            select(RolePermission).where(
                RolePermission.clinic_id == actor.clinic_id,
                RolePermission.role == u["role"],
                RolePermission.permission == u["permission"],
            )
        )
        if row:
            row.allowed = bool(u["allowed"])
        else:
            db.add(
                RolePermission(
                    clinic_id=actor.clinic_id,
                    role=u["role"],
                    permission=u["permission"],
                    allowed=bool(u["allowed"]),
                )
            )
    db.commit()
    return {"updated": len(updates)}

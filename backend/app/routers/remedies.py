"""Remedy master list — autocomplete for the prescription editor.

Two tiers in one table: the system list (`clinic_id IS NULL`, seeded from
`remedy_seed.py`) and each clinic's own additions. Search returns both, with
the clinic's own entries first so a house favourite outranks the polychrest of
the same name.

Binding the prescription editor to this list is what makes outcome analytics
possible later: "Nat Mur" and "Natrum Muriaticum" must be one row, not two.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..audit import CREATE, record
from ..database import get_db
from ..deps import get_current_user, require
from ..models import Remedy, User
from ..schemas import RemedyCreate, RemedyOut

router = APIRouter(prefix="/v1", tags=["remedies"])


@router.get("/remedies", response_model=list[RemedyOut])
def search_remedies(
    q: str = Query(default="", max_length=100),
    limit: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Prefix/substring search over the system list plus this clinic's customs."""
    visible = or_(Remedy.clinic_id.is_(None), Remedy.clinic_id == user.clinic_id)
    stmt = select(Remedy).where(visible)

    term = q.strip()
    if term:
        # Match the written name or the classical abbreviation ("nat-m").
        pattern = f"%{term.lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(Remedy.name).like(pattern),
                func.lower(Remedy.abbreviation).like(pattern),
            )
        )
        # Rank a name that STARTS with the term above one that merely contains
        # it, so typing "sul" offers Sulphur before Hepar Sulphuris.
        starts = func.lower(Remedy.name).like(f"{term.lower()}%")
        stmt = stmt.order_by(
            Remedy.is_custom.desc(), starts.desc(), func.length(Remedy.name), Remedy.name
        )
    else:
        stmt = stmt.order_by(Remedy.is_custom.desc(), Remedy.name)

    return db.scalars(stmt.limit(limit)).all()


@router.post("/remedies", response_model=RemedyOut, status_code=201)
def create_remedy(
    payload: RemedyCreate,
    user: User = Depends(require("knowledge.manage")),
    db: Session = Depends(get_db),
):
    """Add a clinic-specific remedy. Rejects names already visible to the clinic."""
    name = payload.name.strip()
    clash = db.scalar(
        select(Remedy).where(
            func.lower(Remedy.name) == name.lower(),
            or_(Remedy.clinic_id.is_(None), Remedy.clinic_id == user.clinic_id),
        )
    )
    if clash:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"'{clash.name}' is already in the remedy list",
        )

    remedy = Remedy(
        name=name,
        abbreviation=(payload.abbreviation or "").strip() or None,
        common_potencies=payload.common_potencies,
        keynotes=payload.keynotes,
        is_custom=True,
        clinic_id=user.clinic_id,
    )
    db.add(remedy)
    db.flush()
    record(db, user, "remedy", remedy.id, CREATE, diff={"name": [None, name]})
    db.commit()
    db.refresh(remedy)
    return remedy


@router.get("/remedies/{remedy_id}", response_model=RemedyOut)
def get_remedy(
    remedy_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    remedy = db.get(Remedy, remedy_id)
    if not remedy or remedy.clinic_id not in (None, user.clinic_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Remedy not found")
    return remedy

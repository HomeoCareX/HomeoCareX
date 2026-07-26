"""Owner-level analytics: the funnel, remedy outcomes, and lead-source ROI.

These are the questions the clinic owner actually asks and the app could not
answer: how many leads become second visits, which remedy works in this
clinic's hands, and which lead source is worth paying for.

Everything is scoped to the caller's clinic and gated on `telecall.view_all`
(the "see the whole clinic, not just my own row" permission) — a telecaller
must not be able to read the practice's economics.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case as sql_case
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, has_permission
from ..models import (
    Call, Case, Patient, Prescription, PrescriptionItem, User,
)
from ..schemas import DropReasonRow, FunnelOut, LeadSourceRow, RemedyOutcomeRow

router = APIRouter(prefix="/v1/analytics", tags=["analytics"])

# Statuses that mean the patient has actually joined the practice.
JOINED_STATUSES = ("onboarded", "active")


def _require_clinic_view(db: Session, user: User) -> User:
    if not has_permission(db, user, "telecall.view_all"):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Your role cannot view clinic analytics"
        )
    return user


def _pct(numerator: int, denominator: int) -> float:
    return round(numerator * 100.0 / denominator, 1) if denominator else 0.0


def _finalized_counts(db: Session, clinic_id: str) -> dict[str, int]:
    """patient_id -> number of finalized cases. The basis of visit depth."""
    rows = db.execute(
        select(Case.patient_id, func.count())
        .where(Case.clinic_id == clinic_id, Case.status == "finalized")
        .group_by(Case.patient_id)
    ).all()
    return {pid: n for pid, n in rows}


@router.get("/funnel", response_model=FunnelOut)
def funnel(
    days: Optional[int] = Query(
        default=None, ge=1, le=3650,
        description="Restrict to patients created in the last N days. Omit for all time.",
    ),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Leads → contacted → onboarded → 1st visit → 2nd visit → retained.

    `second_visit_rate` is the number that matters: homeopathy is a follow-up
    business, so the share of first-visit patients who came back is the real
    health metric of the practice.
    """
    _require_clinic_view(db, user)

    patient_filter = [Patient.clinic_id == user.clinic_id, Patient.is_active.is_(True)]
    if days:
        patient_filter.append(Patient.created_at >= _cutoff(days))

    patients = db.execute(
        select(Patient.id, Patient.patient_status).where(*patient_filter)
    ).all()
    patient_ids = {pid for pid, _ in patients}
    if not patient_ids:
        return FunnelOut()

    # "Lead" counts everyone who entered the pipeline, including those who have
    # since progressed — otherwise the funnel narrows by re-labelling, not by
    # actual drop-off, and every rate below it is wrong.
    leads = len(patient_ids)
    joined = {pid for pid, st in patients if st in JOINED_STATUSES}

    contacted_rows = db.execute(
        select(Call.patient_id)
        .where(Call.clinic_id == user.clinic_id, Call.outcome == "connected")
        .distinct()
    ).all()
    contacted = len({pid for (pid,) in contacted_rows} & patient_ids)

    counts = _finalized_counts(db, user.clinic_id)
    first_visit = sum(1 for pid, n in counts.items() if pid in patient_ids and n >= 1)
    second_visit = sum(1 for pid, n in counts.items() if pid in patient_ids and n >= 2)
    retained = sum(1 for pid, n in counts.items() if pid in patient_ids and n >= 3)
    total_cases = sum(n for pid, n in counts.items() if pid in patient_ids)

    return FunnelOut(
        leads=leads,
        contacted=contacted,
        onboarded=len(joined),
        first_visit=first_visit,
        second_visit=second_visit,
        retained=retained,
        lead_to_onboard_rate=_pct(len(joined), leads),
        second_visit_rate=_pct(second_visit, first_visit),
        avg_cases_per_patient=(
            round(total_cases / first_visit, 2) if first_visit else 0.0
        ),
    )


def _cutoff(days: int):
    from datetime import datetime, timezone

    return datetime.now(timezone.utc) - timedelta(days=days)


@router.get("/lead-sources", response_model=list[LeadSourceRow])
def lead_sources(
    days: Optional[int] = Query(default=None, ge=1, le=3650),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Which camp / referral / ad actually converts.

    `lead_source` has been captured since day one and never analysed, so this
    is the report that tells the owner where the marketing money should go.
    """
    _require_clinic_view(db, user)

    filters = [Patient.clinic_id == user.clinic_id, Patient.is_active.is_(True)]
    if days:
        filters.append(Patient.created_at >= _cutoff(days))

    rows = db.execute(
        select(
            func.coalesce(Patient.lead_source, "unknown").label("src"),
            func.count().label("leads"),
            func.sum(
                sql_case((Patient.patient_status.in_(JOINED_STATUSES), 1), else_=0)
            ).label("onboarded"),
        )
        .where(*filters)
        .group_by("src")
    ).all()

    counts = _finalized_counts(db, user.clinic_id)
    # Which patients belong to which source, so first-visit can be attributed.
    source_of = dict(
        db.execute(
            select(Patient.id, func.coalesce(Patient.lead_source, "unknown"))
            .where(*filters)
        ).all()
    )
    visits_by_source: dict[str, int] = {}
    for pid, n in counts.items():
        src = source_of.get(pid)
        if src and n >= 1:
            visits_by_source[src] = visits_by_source.get(src, 0) + 1

    out = [
        LeadSourceRow(
            lead_source=src,
            leads=leads,
            onboarded=int(onboarded or 0),
            first_visit=visits_by_source.get(src, 0),
            conversion_rate=_pct(int(onboarded or 0), leads),
        )
        for src, leads, onboarded in rows
    ]
    out.sort(key=lambda r: (-r.leads, r.lead_source))
    return out


@router.get("/drop-reasons", response_model=list[DropReasonRow])
def drop_reasons(
    days: Optional[int] = Query(default=None, ge=1, le=3650),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Why leads are lost — tells the owner what to fix in pricing/positioning."""
    _require_clinic_view(db, user)

    filters = [
        Patient.clinic_id == user.clinic_id,
        Patient.drop_reason.isnot(None),
    ]
    if days:
        filters.append(Patient.created_at >= _cutoff(days))

    rows = db.execute(
        select(Patient.drop_reason, func.count())
        .where(*filters)
        .group_by(Patient.drop_reason)
        .order_by(func.count().desc())
    ).all()
    return [DropReasonRow(drop_reason=r, count=n) for r, n in rows]


@router.get("/remedy-outcomes", response_model=list[RemedyOutcomeRow])
def remedy_outcomes(
    min_cases: int = Query(default=1, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """How each remedy performed in THIS clinic's hands.

    The join is deliberate and easy to get backwards: an outcome is recorded on
    the FOLLOW-UP case but describes the PARENT case's prescription. So we walk
    follow-up → parent → prescription → items, and attribute the outcome to the
    remedies the parent visit actually prescribed.
    """
    _require_clinic_view(db, user)

    parent = Case.__table__.alias("parent")
    rows = db.execute(
        select(PrescriptionItem.remedy_name, Case.outcome, func.count())
        .select_from(Case)
        .join(parent, parent.c.id == Case.parent_case_id)
        .join(Prescription, Prescription.case_id == parent.c.id)
        .join(PrescriptionItem, PrescriptionItem.prescription_id == Prescription.id)
        .where(Case.clinic_id == user.clinic_id, Case.outcome.isnot(None))
        .group_by(PrescriptionItem.remedy_name, Case.outcome)
    ).all()

    tally: dict[str, dict[str, int]] = {}
    for remedy_name, outcome, count in rows:
        tally.setdefault(remedy_name, {})[outcome] = count

    out: list[RemedyOutcomeRow] = []
    for remedy_name, by_outcome in tally.items():
        total = sum(by_outcome.values())
        if total < min_cases:
            continue
        # "not_assessed" means we asked and could not tell — including it in
        # the denominator would understate every remedy's effectiveness.
        assessed = total - by_outcome.get("not_assessed", 0)
        improved = by_outcome.get("better", 0) + by_outcome.get("aggravation_then_better", 0)
        out.append(RemedyOutcomeRow(
            remedy_name=remedy_name,
            total=total,
            better=by_outcome.get("better", 0),
            same=by_outcome.get("same", 0),
            worse=by_outcome.get("worse", 0),
            aggravation_then_better=by_outcome.get("aggravation_then_better", 0),
            not_assessed=by_outcome.get("not_assessed", 0),
            improved_pct=_pct(improved, assessed) if assessed else None,
        ))

    out.sort(key=lambda r: (-r.total, r.remedy_name))
    return out

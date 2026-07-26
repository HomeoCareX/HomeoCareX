"""Telecaller reports, metrics, and growth dashboard (§3.9.4, §3.9.5)."""
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, has_permission
from ..models import (
    Call, Clinic, TelecallerMetricsDaily, TelecallerReport, User,
)
from ..reporting import (
    clinic_conversion_chart, ist_today, run_daily_job, run_rollforward_job,
    run_stuck_processing_job, run_weekly_job,
)
from ..schemas import (
    TelecallerMetricsOut, TelecallerOverviewItem, TelecallerReportOut,
)

router = APIRouter(prefix="/v1", tags=["reports"])


def _now():
    return datetime.now(timezone.utc)


@router.get("/my/reports", response_model=list[TelecallerReportOut])
def my_reports(
    report_type: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role != "telecaller":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only telecallers have reports")
    stmt = select(TelecallerReport).where(
        TelecallerReport.telecaller_id == user.id,
        TelecallerReport.report_type.in_(("daily", "weekly")),
    )
    if report_type:
        stmt = stmt.where(TelecallerReport.report_type == report_type)
    stmt = stmt.order_by(TelecallerReport.period_start.desc()).limit(50)
    return db.scalars(stmt).all()


@router.get("/my/reports/{report_id}", response_model=TelecallerReportOut)
def get_my_report(
    report_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    r = db.get(TelecallerReport, report_id)
    if not r or r.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    if user.role == "telecaller" and r.telecaller_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not your report")
    if r.read_at is None and r.telecaller_id == user.id:
        r.read_at = _now()
        db.commit()
        db.refresh(r)
    return r


@router.get("/my/metrics", response_model=list[TelecallerMetricsOut])
def my_metrics(
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role != "telecaller":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only telecallers have metrics")
    stmt = select(TelecallerMetricsDaily).where(
        TelecallerMetricsDaily.telecaller_id == user.id
    )
    if from_date:
        stmt = stmt.where(TelecallerMetricsDaily.metric_date >= from_date)
    if to_date:
        stmt = stmt.where(TelecallerMetricsDaily.metric_date <= to_date)
    stmt = stmt.order_by(TelecallerMetricsDaily.metric_date).limit(365)
    return db.scalars(stmt).all()


@router.get("/telecallers/overview", response_model=list[TelecallerOverviewItem])
def telecaller_overview(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not has_permission(db, user, "telecall.view_all"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Permission denied")
    telecallers = db.scalars(
        select(User).where(
            User.clinic_id == user.clinic_id,
            User.role == "telecaller",
            User.is_active.is_(True),
        ).order_by(User.name)
    ).all()
    result = []
    for tc in telecallers:
        calls = db.scalars(select(Call).where(Call.telecaller_id == tc.id)).all()
        connected = [c for c in calls if c.outcome == "connected"]
        conversions = [c for c in calls if c.onboarding_decision == "yes"]
        # Rate is against connected calls: an unanswered ring is not a lost pitch.
        rate = round(len(conversions) / len(connected) * 100, 1) if connected else 0.0

        metrics = db.scalars(
            select(TelecallerMetricsDaily)
            .where(TelecallerMetricsDaily.telecaller_id == tc.id)
            .order_by(TelecallerMetricsDaily.metric_date.desc())
            .limit(14)
        ).all()
        avg_scores = next((m.avg_scores for m in metrics if m.avg_scores), None)
        result.append(TelecallerOverviewItem(
            telecaller_id=tc.id, name=tc.name,
            total_calls=len(calls), total_connected=len(connected),
            total_conversions=len(conversions),
            conversion_rate=rate, avg_scores=avg_scores,
            trend=_trend(metrics),
        ))
    return result


def _trend(recent_first: list[TelecallerMetricsDaily]) -> str:
    """Compare the last week of conversion rates against the week before it."""
    rated = [m for m in recent_first if m.calls_connected]
    if len(rated) < 2:
        return "stable"
    half = max(1, len(rated) // 2)
    latest = rated[:half]
    earlier = rated[half:]
    if not earlier:
        return "stable"
    avg_new = sum(m.conversion_rate or 0 for m in latest) / len(latest)
    avg_old = sum(m.conversion_rate or 0 for m in earlier) / len(earlier)
    if avg_new - avg_old > 5:
        return "improving"
    if avg_old - avg_new > 5:
        return "declining"
    return "stable"


@router.get("/telecallers/{telecaller_id}/reports", response_model=list[TelecallerReportOut])
def telecaller_reports(
    telecaller_id: str,
    report_type: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not has_permission(db, user, "telecall.view_all"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Permission denied")
    tc = db.get(User, telecaller_id)
    if not tc or tc.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Telecaller not found")
    stmt = select(TelecallerReport).where(TelecallerReport.telecaller_id == telecaller_id)
    if report_type:
        stmt = stmt.where(TelecallerReport.report_type == report_type)
    stmt = stmt.order_by(TelecallerReport.period_start.desc()).limit(50)
    return db.scalars(stmt).all()


@router.get("/telecallers/{telecaller_id}/metrics", response_model=list[TelecallerMetricsOut])
def telecaller_metrics(
    telecaller_id: str,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not has_permission(db, user, "telecall.view_all"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Permission denied")
    tc = db.get(User, telecaller_id)
    if not tc or tc.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Telecaller not found")
    stmt = select(TelecallerMetricsDaily).where(
        TelecallerMetricsDaily.telecaller_id == telecaller_id
    )
    if from_date:
        stmt = stmt.where(TelecallerMetricsDaily.metric_date >= from_date)
    if to_date:
        stmt = stmt.where(TelecallerMetricsDaily.metric_date <= to_date)
    stmt = stmt.order_by(TelecallerMetricsDaily.metric_date).limit(365)
    return db.scalars(stmt).all()


# ---------------------------------------------------------------------------
# Main doctor: evening digest, clinic conversion chart, manual job triggers
# ---------------------------------------------------------------------------
@router.get("/reports/digests", response_model=list[TelecallerReportOut])
def my_digests(
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """The combined evening digest addressed to this doctor (§11.7)."""
    if not has_permission(db, user, "telecall.view_all"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Permission denied")
    return db.scalars(
        select(TelecallerReport)
        .where(
            TelecallerReport.clinic_id == user.clinic_id,
            TelecallerReport.telecaller_id == user.id,
            TelecallerReport.report_type == "digest",
        )
        .order_by(TelecallerReport.period_start.desc())
        .limit(60)
    ).all()


@router.get("/clinic/conversion-chart")
def conversion_chart(
    weeks: int = Query(default=12, ge=1, le=52),
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """Weekly count of leads that became clinic patients, for the whole clinic."""
    if not has_permission(db, user, "telecall.view_all"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Permission denied")
    return {"weeks": clinic_conversion_chart(db, user.clinic_id, weeks)}


@router.post("/reports/run")
def run_reports_now(
    job: str = Query(default="daily", pattern="^(daily|weekly|rollforward|stuck)$"),
    for_date: Optional[date] = None,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """Run a scheduled job on demand, scoped to the caller's clinic.

    The nightly cron is the normal path; this exists so a main doctor can
    regenerate a report without waiting for 19:00, and so the flow is testable.
    Every job is idempotent, so re-running only refreshes existing rows.
    """
    if not has_permission(db, user, "settings.manage"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the main doctor can run jobs")
    day = for_date or ist_today()
    if job == "daily":
        return run_daily_job(db, day, clinic_id=user.clinic_id)
    if job == "weekly":
        return run_weekly_job(db, day, clinic_id=user.clinic_id)
    if job == "rollforward":
        return run_rollforward_job(db, day)
    return run_stuck_processing_job(db)

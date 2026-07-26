"""Telecaller daily / weekly reports and the main-doctor digest (§3.9.4, §6.1).

Reports are written from the **stored** `call_analyses` rows — audio is never
re-processed (§7, Pipeline B). Everything here is idempotent: re-running a day
or a week overwrites that period's report and metrics rather than duplicating,
so the scheduler can safely replay a run the server slept through.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Iterable, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .ai import write_daily_report, write_digest, write_weekly_report
from .models import (
    Call,
    CallAnalysis,
    CallAssignment,
    Clinic,
    Disease,
    Notification,
    Patient,
    TelecallerMetricsDaily,
    TelecallerReport,
    User,
)

IST = timezone(timedelta(hours=5, minutes=30))

SKILLS = ("opening", "listening", "empathy", "objection_handling", "closing")

# Words too generic to identify a coaching pattern.
_STOPWORDS = {
    "about", "after", "again", "asked", "asking", "answer", "before", "being",
    "could", "didnt", "doesnt", "during", "enough", "every", "first", "great",
    "instead", "into", "issue", "leads", "level", "might", "never", "other",
    "patient", "patients", "properly", "really", "should", "since", "state",
    "still", "their", "there", "these", "thing", "things", "this", "those",
    "telecaller", "understand", "very", "well", "were", "what", "when", "which",
    "while", "with", "without", "would", "your",
}


# ---------------------------------------------------------------------------
# IST calendar helpers
# ---------------------------------------------------------------------------
def ist_now() -> datetime:
    return datetime.now(IST)


def ist_today() -> date:
    return ist_now().date()


def day_bounds_utc(day: date) -> tuple[datetime, datetime]:
    """The UTC half-open interval [start, end) covering one IST calendar day."""
    start = datetime.combine(day, time.min, tzinfo=IST)
    return start.astimezone(timezone.utc), (start + timedelta(days=1)).astimezone(timezone.utc)


def range_bounds_utc(first: date, last: date) -> tuple[datetime, datetime]:
    """UTC interval covering IST days `first`..`last` inclusive."""
    start, _ = day_bounds_utc(first)
    _, end = day_bounds_utc(last)
    return start, end


def week_window(day: date) -> tuple[date, date]:
    """The Mon–Sat working week containing `day` (§3.9.4: no Sunday work)."""
    monday = day - timedelta(days=day.weekday())
    return monday, monday + timedelta(days=5)


def is_working_day(day: date) -> bool:
    """Clinic is closed on Sunday — no daily report is produced (§3.9.4)."""
    return day.weekday() != 6


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    """SQLite hands back naive datetimes; stored values are always UTC."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Repeated-mistake pattern detection (the "feedback adoption" signal)
# ---------------------------------------------------------------------------
def mistake_pattern(text: str) -> frozenset[str]:
    """Reduce a coaching note to the handful of words that identify its theme."""
    words = re.findall(r"[a-z]+", (text or "").lower())
    return frozenset(w for w in words if len(w) > 4 and w not in _STOPWORDS)


def _same_pattern(a: frozenset[str], b: frozenset[str]) -> bool:
    """Two notes describe the same mistake if they share enough rare words."""
    if not a or not b:
        return False
    return len(a & b) >= 2


def cluster_mistakes(notes: Iterable[str]) -> list[dict]:
    """Group free-text coaching notes into themes, most frequent first."""
    clusters: list[dict] = []
    for note in notes:
        pattern = mistake_pattern(note)
        if not pattern:
            continue
        for c in clusters:
            if _same_pattern(pattern, c["_pattern"]):
                c["count"] += 1
                c["_pattern"] = c["_pattern"] | pattern
                break
        else:
            clusters.append({"label": note.strip(), "count": 1, "_pattern": pattern})
    clusters.sort(key=lambda c: -c["count"])
    return clusters


def count_repeated_mistakes(current: list[str], prior: list[str]) -> tuple[int, list[dict]]:
    """How many of this period's mistakes repeat a theme already flagged before.

    This is the number plotted on the feedback-adoption graph (§3.9.5) — a line
    trending down means the telecaller is acting on their coaching.
    """
    prior_patterns = [c["_pattern"] for c in cluster_mistakes(prior)]
    repeated = 0
    repeated_themes: list[dict] = []
    for c in cluster_mistakes(current):
        if any(_same_pattern(c["_pattern"], p) for p in prior_patterns):
            repeated += c["count"]
            repeated_themes.append({"label": c["label"], "count": c["count"]})
    return repeated, repeated_themes


# ---------------------------------------------------------------------------
# Data gathering
# ---------------------------------------------------------------------------
def _calls_in_window(db: Session, telecaller_id: str, first: date, last: date) -> list[Call]:
    start, end = range_bounds_utc(first, last)
    return list(db.scalars(
        select(Call)
        .where(Call.telecaller_id == telecaller_id, Call.called_at >= start, Call.called_at < end)
        .order_by(Call.called_at)
    ).all())


def _analyses_for(db: Session, calls: list[Call]) -> dict[str, CallAnalysis]:
    if not calls:
        return {}
    rows = db.scalars(
        select(CallAnalysis).where(CallAnalysis.call_id.in_([c.id for c in calls]))
    ).all()
    return {r.call_id: r for r in rows}


def _mistake_notes(analyses: Iterable[CallAnalysis]) -> list[str]:
    notes = []
    for a in analyses:
        for m in a.mistakes or []:
            note = (m or {}).get("what_went_wrong")
            if note:
                notes.append(note)
    return notes


def _patient_label(db: Session, patient_id: str) -> str:
    p = db.get(Patient, patient_id)
    if not p:
        return "Unknown lead"
    return f"{p.first_name} {p.last_name or ''}".strip()


def collect_period(
    db: Session, telecaller: User, first: date, last: date, *, prior_days: int = 0
) -> dict:
    """Everything the report writer needs for one telecaller over one period."""
    calls = _calls_in_window(db, telecaller.id, first, last)
    analyses = _analyses_for(db, calls)

    assigned = db.scalar(
        select(func.count()).select_from(CallAssignment).where(
            CallAssignment.telecaller_id == telecaller.id,
            CallAssignment.call_date >= first,
            CallAssignment.call_date <= last,
        )
    ) or 0
    completed = db.scalar(
        select(func.count()).select_from(CallAssignment).where(
            CallAssignment.telecaller_id == telecaller.id,
            CallAssignment.call_date >= first,
            CallAssignment.call_date <= last,
            CallAssignment.status.in_(("done", "rescheduled")),
        )
    ) or 0

    connected = [c for c in calls if c.outcome == "connected"]
    converted = [c for c in calls if c.onboarding_decision == "yes"]
    # Conversion ratio is measured against calls that actually reached a human —
    # a no-answer is not a failed pitch.
    rate = round(len(converted) / len(connected) * 100, 1) if connected else 0.0

    score_totals: dict[str, float] = {}
    scored = 0
    good_moments, game_changers, mistakes_struct = [], [], []
    for c in calls:
        a = analyses.get(c.id)
        if not a:
            continue
        if a.scores:
            scored += 1
            for k in SKILLS:
                if a.scores.get(k) is not None:
                    score_totals[k] = score_totals.get(k, 0) + float(a.scores[k])
        for g in a.good_moments or []:
            good_moments.append({**g, "call_id": c.id, "lead": _patient_label(db, c.patient_id)})
        for g in a.game_changer_lines or []:
            game_changers.append({**g, "call_id": c.id, "lead": _patient_label(db, c.patient_id)})
        for m in a.mistakes or []:
            mistakes_struct.append({**m, "call_id": c.id, "lead": _patient_label(db, c.patient_id)})
    avg_scores = {k: round(v / scored, 1) for k, v in score_totals.items()} if scored else {}

    current_notes = _mistake_notes(analyses.values())
    repeated_count, repeated_themes = 0, []
    if prior_days:
        prior_first = first - timedelta(days=prior_days)
        prior_calls = _calls_in_window(db, telecaller.id, prior_first, first - timedelta(days=1))
        prior_notes = _mistake_notes(_analyses_for(db, prior_calls).values())
        repeated_count, repeated_themes = count_repeated_mistakes(current_notes, prior_notes)

    # The patients who actually became clinic patients this period — this is the
    # list the weekly conversion chart is built from.
    converted_patients = []
    for c in converted:
        p = db.get(Patient, c.patient_id)
        if not p:
            continue
        disease = db.get(Disease, p.primary_disease_id) if p.primary_disease_id else None
        converted_patients.append({
            "patient_id": p.id,
            "name": f"{p.first_name} {p.last_name or ''}".strip(),
            "patient_code": p.patient_code,
            "phone": p.phone,
            "disease": disease.name if disease else None,
            "converted_on": _aware(c.called_at).astimezone(IST).date().isoformat(),
            "call_id": c.id,
        })

    by_day: list[dict] = []
    cursor = first
    while cursor <= last:
        day_calls = [c for c in calls if _aware(c.called_at).astimezone(IST).date() == cursor]
        by_day.append({
            "date": cursor.isoformat(),
            "calls": len(day_calls),
            "connected": sum(1 for c in day_calls if c.outcome == "connected"),
            "conversions": sum(1 for c in day_calls if c.onboarding_decision == "yes"),
        })
        cursor += timedelta(days=1)

    best_call = None
    best_score = -1.0
    for c in calls:
        a = analyses.get(c.id)
        if not a or not a.scores:
            continue
        total = sum(float(a.scores.get(k) or 0) for k in SKILLS)
        if total > best_score:
            best_score = total
            best_call = {"call_id": c.id, "lead": _patient_label(db, c.patient_id),
                         "scores": a.scores}

    return {
        "telecaller_id": telecaller.id,
        "telecaller_name": telecaller.name,
        "period_start": first,
        "period_end": last,
        "calls_assigned": assigned,
        "calls_completed": completed,
        "calls_logged": len(calls),
        "calls_connected": len(connected),
        "conversions": len(converted),
        "conversion_rate": rate,
        "avg_scores": avg_scores,
        "analysed_calls": len(analyses),
        "good_moments": good_moments,
        "game_changer_lines": game_changers,
        "mistakes": mistakes_struct,
        "mistake_themes": [
            {"label": c["label"], "count": c["count"]} for c in cluster_mistakes(current_notes)
        ],
        "repeated_mistakes": repeated_themes,
        "repeated_mistake_count": repeated_count,
        "converted_patients": converted_patients,
        "by_day": by_day,
        "best_call": best_call,
        "call_references": [
            {"call_id": c.id, "label": f"{_patient_label(db, c.patient_id)} · {c.outcome}"}
            for c in calls
        ],
    }


# ---------------------------------------------------------------------------
# Metrics rollup (powers the growth graphs — §5.24)
# ---------------------------------------------------------------------------
def upsert_daily_metrics(db: Session, telecaller: User, day: date, data: dict) -> None:
    row = db.scalar(
        select(TelecallerMetricsDaily).where(
            TelecallerMetricsDaily.telecaller_id == telecaller.id,
            TelecallerMetricsDaily.metric_date == day,
        )
    )
    values = dict(
        clinic_id=telecaller.clinic_id,
        calls_assigned=data["calls_assigned"],
        calls_completed=data["calls_completed"],
        calls_connected=data["calls_connected"],
        conversions=data["conversions"],
        conversion_rate=data["conversion_rate"],
        avg_scores=data["avg_scores"] or None,
        repeated_mistake_count=data["repeated_mistake_count"],
    )
    if row:
        for k, v in values.items():
            setattr(row, k, v)
    else:
        db.add(TelecallerMetricsDaily(telecaller_id=telecaller.id, metric_date=day, **values))
    db.flush()


# ---------------------------------------------------------------------------
# Report writers
# ---------------------------------------------------------------------------
def _save_report(
    db: Session, clinic_id: str, recipient_id: str, report_type: str,
    first: date, last: date, content: str, metrics: dict, call_refs: list,
) -> TelecallerReport:
    existing = db.scalar(
        select(TelecallerReport).where(
            TelecallerReport.telecaller_id == recipient_id,
            TelecallerReport.report_type == report_type,
            TelecallerReport.period_start == first,
        )
    )
    if existing:
        existing.content = content
        existing.metrics = metrics
        existing.call_references = call_refs
        existing.period_end = last
        existing.generated_at = datetime.now(timezone.utc)
        db.flush()
        return existing
    row = TelecallerReport(
        clinic_id=clinic_id, telecaller_id=recipient_id, report_type=report_type,
        period_start=first, period_end=last, content=content, metrics=metrics,
        call_references=call_refs,
    )
    db.add(row)
    db.flush()
    return row


def _public_metrics(data: dict) -> dict:
    """The slice of the gathered data that is stored on the report row."""
    return {
        k: data[k] for k in (
            "calls_assigned", "calls_completed", "calls_logged", "calls_connected",
            "conversions", "conversion_rate", "avg_scores", "repeated_mistakes",
            "repeated_mistake_count", "converted_patients", "by_day",
            "mistake_themes", "best_call",
        )
    }


def generate_daily_report(
    db: Session, telecaller: User, day: date, *, notify: bool = True
) -> Optional[TelecallerReport]:
    """Daily coaching report for one telecaller (§3.9.4, Mon–Sat 19:00 IST)."""
    if not is_working_day(day):
        return None
    # Look back a fortnight so "you did this again" is measured against recent
    # coaching, not against the telecaller's entire history.
    data = collect_period(db, telecaller, day, day, prior_days=14)
    upsert_daily_metrics(db, telecaller, day, data)
    if data["calls_logged"] == 0:
        db.commit()
        return None

    content = write_daily_report(data)
    report = _save_report(
        db, telecaller.clinic_id, telecaller.id, "daily", day, day,
        content, _public_metrics(data), data["call_references"],
    )
    if notify:
        db.add(Notification(
            clinic_id=telecaller.clinic_id, user_id=telecaller.id, type="report_daily",
            message="તમારો આજનો રિપોર્ટ તૈયાર છે — your daily call report is ready.",
            entity_type="report", entity_id=report.id,
        ))
    db.commit()
    return report


def generate_weekly_report(
    db: Session, telecaller: User, any_day_in_week: date, *, notify: bool = True
) -> Optional[TelecallerReport]:
    """Weekly report for one telecaller (§3.9.4, Saturday 17:00 IST)."""
    first, last = week_window(any_day_in_week)
    # Compare this week's mistakes against the four preceding weeks to surface
    # patterns that keep coming back.
    data = collect_period(db, telecaller, first, last, prior_days=28)
    if data["calls_logged"] == 0:
        return None

    content = write_weekly_report(data)
    report = _save_report(
        db, telecaller.clinic_id, telecaller.id, "weekly", first, last,
        content, _public_metrics(data), data["call_references"],
    )
    # The weekly repeated-mistake count belongs on the last day of the week so
    # the feedback-adoption graph has one point per week.
    upsert_daily_metrics(
        db, telecaller, last,
        {**collect_period(db, telecaller, last, last, prior_days=14),
         "repeated_mistake_count": data["repeated_mistake_count"]},
    )
    if notify:
        db.add(Notification(
            clinic_id=telecaller.clinic_id, user_id=telecaller.id, type="report_weekly",
            message="તમારો આ અઠવાડિયાનો રિપોર્ટ તૈયાર છે — your weekly growth report is ready.",
            entity_type="report", entity_id=report.id,
        ))
    db.commit()
    return report


def _active_telecallers(db: Session, clinic_id: str) -> list[User]:
    return list(db.scalars(
        select(User).where(
            User.clinic_id == clinic_id, User.role == "telecaller", User.is_active.is_(True)
        ).order_by(User.name)
    ).all())


def generate_main_doctor_digest(
    db: Session, clinic: Clinic, day: date, *, notify: bool = True
) -> Optional[TelecallerReport]:
    """One evening digest covering every telecaller, for the main doctor (§11.7).

    Stored in `telecaller_reports` with `report_type='digest'`; the
    `telecaller_id` column holds the *recipient* doctor so the existing UNIQUE
    (telecaller_id, report_type, period_start) keeps regeneration idempotent.
    """
    if not is_working_day(day):
        return None
    # Senior doctors hold the same "view all telecaller reports" right as the
    # main doctor (§2 matrix), so the digest is addressed to both.
    doctors = db.scalars(
        select(User).where(
            User.clinic_id == clinic.id,
            User.role.in_(("main_doctor", "senior_doctor")),
            User.is_active.is_(True),
        )
    ).all()
    if not doctors:
        return None

    per_caller = []
    for tc in _active_telecallers(db, clinic.id):
        d = collect_period(db, tc, day, day, prior_days=14)
        if d["calls_logged"] or d["calls_assigned"]:
            per_caller.append(d)
    if not per_caller:
        return None

    totals = {
        "calls_assigned": sum(d["calls_assigned"] for d in per_caller),
        "calls_logged": sum(d["calls_logged"] for d in per_caller),
        "calls_connected": sum(d["calls_connected"] for d in per_caller),
        "conversions": sum(d["conversions"] for d in per_caller),
        "converted_patients": [p for d in per_caller for p in d["converted_patients"]],
    }
    totals["conversion_rate"] = (
        round(totals["conversions"] / totals["calls_connected"] * 100, 1)
        if totals["calls_connected"] else 0.0
    )
    content = write_digest(clinic.name, day, per_caller, totals)

    last_report = None
    for doctor in doctors:
        last_report = _save_report(
            db, clinic.id, doctor.id, "digest", day, day, content,
            {**totals, "telecallers": [
                {k: d[k] for k in (
                    "telecaller_id", "telecaller_name", "calls_assigned", "calls_logged",
                    "calls_connected", "conversions", "conversion_rate", "avg_scores",
                    "repeated_mistake_count",
                )} for d in per_caller
            ]},
            [],
        )
        if notify:
            db.add(Notification(
                clinic_id=clinic.id, user_id=doctor.id, type="report_digest",
                message=(
                    f"Today's telecalling digest: {totals['conversions']} conversion(s) "
                    f"from {totals['calls_connected']} connected call(s)."
                ),
                entity_type="report", entity_id=last_report.id,
            ))
    db.commit()
    return last_report


# ---------------------------------------------------------------------------
# Job entry points (called by the scheduler and the manual-trigger endpoints)
# ---------------------------------------------------------------------------
def run_daily_job(db: Session, day: Optional[date] = None, clinic_id: Optional[str] = None) -> dict:
    day = day or ist_today()
    if not is_working_day(day):
        return {"skipped": "sunday", "date": day.isoformat()}
    clinics = _target_clinics(db, clinic_id)
    reports, digests = 0, 0
    for clinic in clinics:
        for tc in _active_telecallers(db, clinic.id):
            if generate_daily_report(db, tc, day):
                reports += 1
        if generate_main_doctor_digest(db, clinic, day):
            digests += 1
    return {"date": day.isoformat(), "daily_reports": reports, "digests": digests}


def run_weekly_job(db: Session, day: Optional[date] = None, clinic_id: Optional[str] = None) -> dict:
    day = day or ist_today()
    first, last = week_window(day)
    clinics = _target_clinics(db, clinic_id)
    reports = 0
    for clinic in clinics:
        for tc in _active_telecallers(db, clinic.id):
            if generate_weekly_report(db, tc, day):
                reports += 1
    return {"week": f"{first.isoformat()}..{last.isoformat()}", "weekly_reports": reports}


def run_rollforward_job(db: Session, day: Optional[date] = None) -> dict:
    """Create today's assignments for calls a telecaller pushed to today (§6.1)."""
    day = day or ist_today()
    created = 0
    due = db.scalars(
        select(CallAssignment).where(
            CallAssignment.rescheduled_to == day,
            CallAssignment.status == "rescheduled",
        )
    ).all()
    for a in due:
        exists = db.scalar(
            select(CallAssignment).where(
                CallAssignment.patient_id == a.patient_id,
                CallAssignment.telecaller_id == a.telecaller_id,
                CallAssignment.call_date == day,
            )
        )
        if exists:
            continue
        db.add(CallAssignment(
            clinic_id=a.clinic_id, patient_id=a.patient_id, telecaller_id=a.telecaller_id,
            assigned_by=a.assigned_by, call_date=day, priority=a.priority,
        ))
        created += 1
    db.commit()
    return {"date": day.isoformat(), "assignments_created": created}


def run_stuck_processing_job(db: Session, older_than_minutes: int = 30) -> dict:
    """Re-queue recordings wedged in transcribing/analyzing (§6.1)."""
    from .routers.telecalling import process_call

    cutoff = datetime.now(timezone.utc) - timedelta(minutes=older_than_minutes)
    stuck = [
        c for c in db.scalars(
            select(Call).where(Call.processing_status.in_(("pending", "transcribing", "analyzing")))
        ).all()
        if (_aware(c.updated_at) or _aware(c.created_at)) < cutoff
    ]
    for call in stuck:
        call.processing_status = "pending"
    db.commit()
    for call in stuck:
        process_call(call.id)
    return {"requeued": len(stuck)}


def _target_clinics(db: Session, clinic_id: Optional[str]) -> list[Clinic]:
    stmt = select(Clinic).where(Clinic.is_active.is_(True))
    if clinic_id:
        stmt = stmt.where(Clinic.id == clinic_id)
    return list(db.scalars(stmt).all())


def clinic_conversion_chart(db: Session, clinic_id: str, weeks: int = 12) -> list[dict]:
    """Week-by-week count of leads that became clinic patients (§3.9.5).

    Counts the converting *call*, not the patient row, so a lead that converts
    is attributed to the week the telecaller closed it.
    """
    today = ist_today()
    this_monday, _ = week_window(today)
    out = []
    for i in range(weeks - 1, -1, -1):
        first = this_monday - timedelta(weeks=i)
        last = first + timedelta(days=5)
        start, end = range_bounds_utc(first, last)
        calls = db.scalars(
            select(Call).where(
                Call.clinic_id == clinic_id, Call.called_at >= start, Call.called_at < end
            )
        ).all()
        connected = sum(1 for c in calls if c.outcome == "connected")
        conversions = sum(1 for c in calls if c.onboarding_decision == "yes")
        out.append({
            "week_start": first.isoformat(),
            "week_end": last.isoformat(),
            "calls": len(calls),
            "connected": connected,
            "conversions": conversions,
            # None, not 0.0, for a week with no connected calls — plotting it as
            # 0% reads as "we converted nobody" when nobody was even called.
            "conversion_rate": round(conversions / connected * 100, 1) if connected else None,
        })
    return out

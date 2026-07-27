import logging
import os
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import (
    APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request,
    UploadFile, status,
)
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..ai import ai_configured, analyze_transcript, transcribe_audio
from ..audit import CREATE, UPDATE, diff_of, record, record_read, snapshot
from ..case_flow import set_status
from ..config import settings
from ..database import SessionLocal, get_db
from ..deps import get_current_user, has_permission, require
from ..models import (
    Analysis, AuditLog, Case, CaseMedia, CaseStatusHistory, Clinic,
    Notification, Patient, Prescription, PrescriptionItem, Transcript, User,
)
from ..pdf import prescription_pdf_path, render_prescription_pdf
from ..schemas import (
    AnalysisFeedback, AnalysisOut, AssessmentUpdate, CaseDetailOut, CaseMediaOut,
    CaseOut, CaseStatusHistoryOut, DueFollowUpOut, FollowUpCreate, OutcomeUpdate,
    ParentCaseOut, PatientMiniOut, PrescriptionItemOut, PrescriptionOut,
    RefineRequest, ReturnCase, TranscriptEdit,
)

log = logging.getLogger(__name__)

router = APIRouter(prefix="/v1", tags=["cases"])

AUDIO_EXTS = {".m4a", ".mp3", ".wav", ".webm", ".ogg", ".aac"}
# `failed` is assessable on purpose: when transcription keeps failing the
# clinician must still be able to write the case up by hand and submit it,
# rather than being stuck with a case that can only be reprocessed.
ASSESSABLE_STATUSES = ("ai_ready", "in_assessment", "returned", "failed")


def _now():
    return datetime.now(timezone.utc)


def _case_media_dir(clinic_id: str, case_id: str) -> str:
    path = os.path.join(settings.media_dir, clinic_id, case_id)
    os.makedirs(path, exist_ok=True)
    return path


def _to_detail(db: Session, case: Case) -> CaseDetailOut:
    media = db.scalars(select(CaseMedia).where(CaseMedia.case_id == case.id)).all()
    transcript = db.scalar(
        select(Transcript).where(Transcript.case_id == case.id).order_by(Transcript.version.desc())
    )
    analysis = db.scalar(
        select(Analysis).where(Analysis.case_id == case.id, Analysis.is_selected.is_(True))
    )
    prescription = db.scalar(select(Prescription).where(Prescription.case_id == case.id))
    patient = db.get(Patient, case.patient_id)

    out = CaseDetailOut.model_validate(case)
    out.media = [CaseMediaOut.model_validate(m) for m in media]
    out.transcript = transcript
    out.analysis = analysis
    out.patient = PatientMiniOut.model_validate(patient) if patient else None
    out.ai_mock_mode = not ai_configured()
    if prescription:
        p_out = PrescriptionOut.model_validate(prescription)
        p_out.items = [
            PrescriptionItemOut.model_validate(i)
            for i in _prescription_items(db, prescription.id)
        ]
        out.prescription = p_out
    if case.parent_case_id:
        out.parent = _parent_summary(db, case.parent_case_id)
    return out


def _prescription_items(db: Session, prescription_id: str) -> list[PrescriptionItem]:
    return list(db.scalars(
        select(PrescriptionItem)
        .where(PrescriptionItem.prescription_id == prescription_id)
        .order_by(PrescriptionItem.sort_order)
    ).all())


def _parent_summary(db: Session, parent_case_id: str) -> Optional[ParentCaseOut]:
    """What was prescribed last time — the input to the second prescription."""
    parent = db.get(Case, parent_case_id)
    if not parent:
        return None
    out = ParentCaseOut.model_validate(parent)
    prescription = db.scalar(
        select(Prescription).where(Prescription.case_id == parent.id)
    )
    if prescription:
        out.general_advice = prescription.general_advice
        out.items = [
            PrescriptionItemOut.model_validate(i)
            for i in _prescription_items(db, prescription.id)
        ]
    return out


@router.post("/patients/{patient_id}/cases", response_model=CaseOut, status_code=201)
def create_case(
    patient_id: str,
    request: Request,
    user: User = Depends(require("case.record")),
    db: Session = Depends(get_db),
):
    patient = db.get(Patient, patient_id)
    if not patient or patient.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    case = Case(clinic_id=user.clinic_id, patient_id=patient_id, taken_by=user.id, status="draft")
    db.add(case)
    db.flush()
    # The opening history row: without it a case's timeline starts mid-story.
    db.add(CaseStatusHistory(
        case_id=case.id, from_status=None, to_status="draft", changed_by=user.id,
    ))
    record(db, user, "case", case.id, CREATE,
           diff={"patient_id": [None, patient_id]}, request=request)
    db.commit()
    db.refresh(case)
    return case


@router.get("/patients/{patient_id}/cases", response_model=list[CaseOut])
def list_patient_cases(
    patient_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    patient = db.get(Patient, patient_id)
    if not patient or patient.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    if user.role == "telecaller" and patient.assigned_telecaller_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Access denied")
    return db.scalars(
        select(Case).where(Case.patient_id == patient_id).order_by(Case.created_at.desc())
    ).all()


@router.get("/cases/queue", response_model=list[CaseOut])
def review_queue(
    status_filter: str = "submitted",
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    if not has_permission(db, user, "case.approve"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot review cases")
    stmt = select(Case).where(Case.clinic_id == user.clinic_id)
    if status_filter != "all":
        stmt = stmt.where(Case.status == status_filter)
    stmt = stmt.order_by(Case.submitted_at.desc().nullslast(), Case.created_at.desc())
    return db.scalars(stmt).all()


@router.get("/cases/{case_id}", response_model=CaseDetailOut)
def get_case(
    case_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    if user.role == "telecaller":
        patient = db.get(Patient, case.patient_id)
        if not patient or patient.assigned_telecaller_id != user.id:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Access denied")
    detail = _to_detail(db, case)
    # §8 requires reads of clinical data to be logged, not just writes.
    record_read(db, user, "case", case.id, request=request)
    return detail


@router.get("/cases/{case_id}/history", response_model=list[CaseStatusHistoryOut])
def case_history(
    case_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """Every state change this case has been through, oldest first."""
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    return db.scalars(
        select(CaseStatusHistory)
        .where(CaseStatusHistory.case_id == case_id)
        .order_by(CaseStatusHistory.created_at, CaseStatusHistory.id)
    ).all()


def _process_case(case_id: str, media_id: str) -> None:
    """Runs in a background task with its own DB session."""
    db = SessionLocal()
    try:
        case = db.get(Case, case_id)
        media = db.get(CaseMedia, media_id)
        if not case or not media:
            return
        if case.status != "processing":
            set_status(db, case, "processing", comment="Recording uploaded")
        db.commit()

        try:
            t = transcribe_audio(media.storage_path)
        except Exception as e:
            set_status(db, case, "failed", comment=f"Transcription failed: {e}"[:500])
            case.error_message = str(e)
            db.commit()
            return
        db.add(Transcript(
            case_id=case_id, version=0, language=t.get("language", "mixed"),
            content=t["content"], segments=t.get("segments"), ai_model=t["ai_model"],
        ))

        patient = db.get(Patient, case.patient_id)
        try:
            a = analyze_transcript(
                t["content"],
                f"{patient.first_name} {patient.last_name or ''}".strip(),
                patient.age_years, patient.gender,
            )
        except Exception as e:
            set_status(db, case, "failed", comment=f"Analysis failed: {e}"[:500])
            case.error_message = str(e)
            db.commit()
            return

        case.chief_complaint_summary = a.get("chief_complaint_summary")
        db.add(Analysis(
            case_id=case_id, version=1, is_selected=True,
            clinical_analysis=a.get("clinical_analysis"),
            remedy_suggestions=a.get("remedy_suggestions"),
            rubrics=a.get("rubrics"), miasm=a.get("miasm"),
            raw_response=a.get("raw_response"), ai_model=a.get("ai_model"),
        ))
        set_status(db, case, "ai_ready", comment="Transcription and analysis complete")
        db.commit()
    finally:
        db.close()


@router.post("/cases/{case_id}/media", status_code=202)
def upload_media(
    case_id: str,
    file: UploadFile,
    background_tasks: BackgroundTasks,
    user: User = Depends(require("case.record")),
    db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    if case.status not in ("draft", "failed"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Case is already {case.status}")

    ext = os.path.splitext(file.filename or "")[1].lower() or ".webm"
    is_video = (file.content_type or "").startswith("video/")
    dest_dir = _case_media_dir(user.clinic_id, case_id)
    dest_path = os.path.join(dest_dir, f"{uuid.uuid4()}{ext}")
    data = file.file.read()
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Empty file")
    with open(dest_path, "wb") as f:
        f.write(data)

    media = CaseMedia(
        case_id=case_id,
        media_type="video" if is_video else "audio",
        storage_path=dest_path,
        mime_type=file.content_type,
        size_bytes=len(data),
    )
    db.add(media)
    case.error_message = None
    db.commit()
    db.refresh(media)

    background_tasks.add_task(_process_case, case_id, media.id)
    return {"media_id": media.id, "case_id": case_id, "status": "processing_queued"}


@router.get("/cases/{case_id}/media/{media_id}/file")
def get_media_file(
    case_id: str, media_id: str,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    media = db.get(CaseMedia, media_id)
    if not media or media.case_id != case_id or not os.path.exists(media.storage_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Media not found")
    return FileResponse(media.storage_path, media_type=media.mime_type or "application/octet-stream")


@router.post("/cases/{case_id}/reprocess", status_code=202)
def reprocess_case(
    case_id: str, background_tasks: BackgroundTasks,
    user: User = Depends(require("case.record")), db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    media = db.scalar(
        select(CaseMedia).where(CaseMedia.case_id == case_id).order_by(CaseMedia.created_at.desc())
    )
    if not media:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No recording uploaded yet")
    set_status(db, case, "processing", actor=user, comment="Reprocess requested")
    case.error_message = None
    db.commit()
    background_tasks.add_task(_process_case, case_id, media.id)
    return {"status": "processing_queued"}


@router.put("/cases/{case_id}/assessment", response_model=CaseDetailOut)
def save_assessment(
    case_id: str, payload: AssessmentUpdate, request: Request,
    user: User = Depends(require("case.assess")), db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    if case.status not in ASSESSABLE_STATUSES:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Case cannot be assessed in status {case.status}")

    before = snapshot(case, ("assistant_comment", "next_visit_date"))
    case.assistant_comment = payload.assistant_comment
    if payload.next_visit_date is not None:
        case.next_visit_date = payload.next_visit_date
    if case.status in ("ai_ready", "failed"):
        set_status(db, case, "in_assessment", actor=user)

    prescription = db.scalar(select(Prescription).where(Prescription.case_id == case_id))
    if not prescription:
        prescription = Prescription(case_id=case_id, written_by=user.id, status="draft")
        db.add(prescription)
        db.flush()
    prescription.general_advice = payload.general_advice
    prescription.written_by = user.id

    db.query(PrescriptionItem).filter(PrescriptionItem.prescription_id == prescription.id).delete()
    for i, item in enumerate(payload.items):
        db.add(PrescriptionItem(
            prescription_id=prescription.id, sort_order=i,
            **item.model_dump(),
        ))

    changes = diff_of(before, snapshot(case, ("assistant_comment", "next_visit_date")))
    changes["remedies"] = [None, ", ".join(i.remedy_name for i in payload.items) or None]
    record(db, user, "case", case.id, UPDATE, diff=changes, request=request)

    db.commit()
    db.refresh(case)
    return _to_detail(db, case)


@router.post("/cases/{case_id}/submit", response_model=CaseDetailOut)
def submit_case(
    case_id: str, request: Request,
    user: User = Depends(require("case.assess")), db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    if case.status not in ("in_assessment", "returned"):
        # Don't tell a draft case to "save an assessment" — it cannot be
        # assessed until a recording has been processed.
        detail = (
            "Record or upload the consultation first"
            if case.status in ("draft", "processing")
            else "Save an assessment (comment or prescription) before submitting"
        )
        raise HTTPException(status.HTTP_409_CONFLICT, detail)
    prescription = db.scalar(select(Prescription).where(Prescription.case_id == case_id))
    has_items = prescription and db.scalar(
        select(func.count()).select_from(PrescriptionItem).where(PrescriptionItem.prescription_id == prescription.id)
    )
    if not case.assistant_comment and not has_items:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Add an assessment comment or at least one remedy first")

    set_status(db, case, "submitted", actor=user, comment="Sent for review")
    case.submitted_at = _now()
    case.doctor_feedback = None
    record(db, user, "case", case.id, UPDATE,
           diff={"status": ["in_assessment", "submitted"]}, request=request)

    reviewers = db.scalars(
        select(User).where(
            User.clinic_id == user.clinic_id, User.role == "main_doctor", User.is_active.is_(True),
        )
    ).all()
    patient = db.get(Patient, case.patient_id)
    for r in reviewers:
        db.add(Notification(
            clinic_id=user.clinic_id, user_id=r.id, type="case_submitted",
            message=f"{user.name} submitted a case for {patient.first_name} {patient.last_name or ''} — ready for your review.",
            entity_type="case", entity_id=case.id,
        ))
    db.commit()
    db.refresh(case)
    return _to_detail(db, case)


@router.post("/cases/{case_id}/approve", response_model=CaseDetailOut)
def approve_case(
    case_id: str, request: Request,
    user: User = Depends(require("case.approve")), db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    if case.status != "submitted":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Case is {case.status}, not awaiting review")

    clinic = db.get(Clinic, user.clinic_id)
    count = db.scalar(
        select(func.count()).select_from(Case).where(
            Case.clinic_id == user.clinic_id, Case.case_number.isnot(None),
        )
    )
    year = _now().year
    case.case_number = f"{clinic.case_prefix}-C-{year}-{count + 1:05d}"
    set_status(db, case, "finalized", actor=user, comment="Approved")
    case.finalized_at = _now()
    case.reviewed_by = user.id

    prescription = db.scalar(select(Prescription).where(Prescription.case_id == case_id))
    if prescription:
        prescription.status = "approved"
        prescription.approved_by = user.id

    db.add(Notification(
        clinic_id=user.clinic_id, user_id=case.taken_by, type="case_approved",
        message=f"Case {case.case_number} was approved by {user.name}.",
        entity_type="case", entity_id=case.id,
    ))
    record(db, user, "case", case.id, UPDATE,
           diff={"status": ["submitted", "finalized"],
                 "case_number": [None, case.case_number]}, request=request)
    db.commit()
    db.refresh(case)

    # The approved prescription is the artefact the patient leaves with, so it
    # is generated here rather than on demand — but a PDF failure must never
    # un-approve a clinically finished case. Log it and carry on; the download
    # endpoint regenerates lazily.
    _try_build_pdf(db, case)

    return _to_detail(db, case)


def _build_prescription_pdf(db: Session, case: Case) -> Optional[str]:
    """Render the approved Rx to disk and store the path on the case."""
    prescription = db.scalar(select(Prescription).where(Prescription.case_id == case.id))
    if not prescription:
        return None
    clinic = db.get(Clinic, case.clinic_id)
    patient = db.get(Patient, case.patient_id)
    doctor = db.get(User, case.reviewed_by or case.taken_by)
    path = prescription_pdf_path(settings.media_dir, case.clinic_id, case.id)
    render_prescription_pdf(
        path=path, clinic=clinic, patient=patient, case=case, doctor=doctor,
        items=_prescription_items(db, prescription.id),
        general_advice=prescription.general_advice,
        next_visit_date=case.next_visit_date,
    )
    case.pdf_url = os.path.relpath(path, settings.media_dir)
    return path


def _try_build_pdf(db: Session, case: Case) -> Optional[str]:
    try:
        path = _build_prescription_pdf(db, case)
        db.commit()
        return path
    except Exception:
        db.rollback()
        log.exception("prescription PDF generation failed for case %s", case.id)
        return None


@router.get("/cases/{case_id}/prescription.pdf")
def download_prescription_pdf(
    case_id: str, request: Request,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """The printable prescription. Only available once the case is finalized."""
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    if case.status != "finalized":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Prescription is not approved yet — a draft cannot be printed",
        )

    path = os.path.join(settings.media_dir, case.pdf_url) if case.pdf_url else None
    if not path or not os.path.exists(path):
        # Approved before PDFs existed, or generation failed at approval time.
        path = _try_build_pdf(db, case)
    if not path or not os.path.exists(path):
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "No prescription recorded for this case"
        )

    record_read(db, user, "prescription", case.id, request=request)
    filename = f"{case.case_number or 'prescription'}.pdf".replace("/", "-")
    return FileResponse(path, media_type="application/pdf", filename=filename)


@router.post("/cases/{case_id}/return", response_model=CaseDetailOut)
def return_case(
    case_id: str, payload: ReturnCase, request: Request,
    user: User = Depends(require("case.approve")), db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    if case.status != "submitted":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Case is {case.status}, not awaiting review")

    set_status(db, case, "returned", actor=user, comment=payload.feedback)
    case.doctor_feedback = payload.feedback
    db.add(Notification(
        clinic_id=user.clinic_id, user_id=case.taken_by, type="case_returned",
        message=f"{user.name} returned a case with feedback: {payload.feedback[:120]}",
        entity_type="case", entity_id=case.id,
    ))
    record(db, user, "case", case.id, UPDATE,
           diff={"status": ["submitted", "returned"]}, request=request)
    db.commit()
    db.refresh(case)
    return _to_detail(db, case)


# ---------------------------------------------------------------------------
# Follow-up engine
#
# Homeopathy is a follow-up business — the second and third visits are the
# practice. Until now nothing recorded when a patient was due back, nothing
# created the follow-up case, and nobody was reminded, so the main revenue line
# was invisible to the app.
# ---------------------------------------------------------------------------


@router.get("/cases/follow-ups/due", response_model=list[DueFollowUpOut])
def due_follow_ups(
    within_days: int = Query(
        default=7, ge=0, le=90,
        description="Include visits due within the next N days as well as overdue ones.",
    ),
    include_overdue: bool = True,
    limit: int = Query(default=100, ge=1, le=500),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Finalized cases whose next visit is due and that have no follow-up yet.

    A case drops off this list the moment its follow-up is created, so the
    reception desk is looking at work outstanding rather than history.
    """
    today = date.today()
    horizon = today + timedelta(days=within_days)

    # Any case that already has a child is done, regardless of that child's state.
    has_child = select(Case.parent_case_id).where(
        Case.parent_case_id.isnot(None), Case.clinic_id == user.clinic_id
    )

    stmt = (
        select(Case, Patient)
        .join(Patient, Patient.id == Case.patient_id)
        .where(
            Case.clinic_id == user.clinic_id,
            Case.status == "finalized",
            Case.next_visit_date.isnot(None),
            Case.next_visit_date <= horizon,
            Case.id.notin_(has_child),
        )
        .order_by(Case.next_visit_date)
        .limit(limit)
    )
    if not include_overdue:
        stmt = stmt.where(Case.next_visit_date >= today)

    rows = db.execute(stmt).all()

    # One query for the last remedy of every case on the page, rather than a
    # per-row lookup — this list is rendered on the dashboard on every load.
    case_ids = [c.id for c, _ in rows]
    remedy_by_case: dict[str, str] = {}
    if case_ids:
        for case_id, remedy_name in db.execute(
            select(Prescription.case_id, PrescriptionItem.remedy_name)
            .join(PrescriptionItem, PrescriptionItem.prescription_id == Prescription.id)
            .where(Prescription.case_id.in_(case_ids))
            .order_by(PrescriptionItem.sort_order)
        ).all():
            remedy_by_case.setdefault(case_id, remedy_name)

    return [
        DueFollowUpOut(
            case_id=case.id,
            case_number=case.case_number,
            patient_id=patient.id,
            patient_name=f"{patient.first_name} {patient.last_name or ''}".strip(),
            patient_phone=patient.phone,
            next_visit_date=case.next_visit_date,
            days_overdue=max((today - case.next_visit_date).days, 0),
            chief_complaint_summary=case.chief_complaint_summary,
            last_remedy=remedy_by_case.get(case.id),
        )
        for case, patient in rows
    ]


@router.post("/cases/{case_id}/follow-up", response_model=CaseDetailOut, status_code=201)
def create_follow_up(
    case_id: str, payload: FollowUpCreate, request: Request,
    user: User = Depends(require("case.record")), db: Session = Depends(get_db),
):
    """Open a follow-up visit against a finalized case.

    The outcome in the payload is recorded on the NEW case but describes how
    the patient responded to the PARENT case's prescription — that is the pair
    the remedy-outcome analytics joins on.
    """
    parent = db.get(Case, case_id)
    if not parent or parent.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    if parent.status != "finalized":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Case is {parent.status} — only a finalized case can have a follow-up",
        )

    existing = db.scalar(select(Case).where(Case.parent_case_id == parent.id))
    if existing:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This case already has a follow-up",
        )

    follow_up = Case(
        clinic_id=user.clinic_id,
        patient_id=parent.patient_id,
        taken_by=user.id,
        status="draft",
        case_type="followup",
        parent_case_id=parent.id,
        chief_complaint_summary=(
            parent.chief_complaint_summary if payload.carry_forward_complaint else None
        ),
        outcome=payload.outcome,
        outcome_note=payload.outcome_note,
        outcome_recorded_at=_now() if payload.outcome else None,
        outcome_recorded_by=user.id if payload.outcome else None,
    )
    db.add(follow_up)
    db.flush()
    db.add(CaseStatusHistory(
        case_id=follow_up.id, from_status=None, to_status="draft",
        changed_by=user.id,
        comment=f"Follow-up of {parent.case_number or parent.id}",
    ))
    record(db, user, "case", follow_up.id, CREATE,
           diff={"parent_case_id": [None, parent.id],
                 "outcome": [None, payload.outcome]}, request=request)
    db.commit()
    db.refresh(follow_up)
    return _to_detail(db, follow_up)


@router.put("/cases/{case_id}/outcome", response_model=CaseDetailOut)
def record_outcome(
    case_id: str, payload: OutcomeUpdate, request: Request,
    user: User = Depends(require("case.assess")), db: Session = Depends(get_db),
):
    """Record how the patient responded to the previous prescription.

    Only meaningful on a follow-up: without a parent there is no prescription
    for the outcome to be an outcome *of*, and the analytics join would drop it
    silently. Rejecting it here keeps the data honest.
    """
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    if not case.parent_case_id:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Outcomes are recorded on a follow-up case — this is a first visit",
        )

    before = snapshot(case, ("outcome", "outcome_note"))
    case.outcome = payload.outcome
    case.outcome_note = payload.outcome_note
    case.outcome_recorded_at = _now()
    case.outcome_recorded_by = user.id

    changes = diff_of(before, snapshot(case, ("outcome", "outcome_note")))
    if changes:
        record(db, user, "case", case.id, UPDATE, diff=changes, request=request)
    db.commit()
    db.refresh(case)
    return _to_detail(db, case)


# ---------- Transcript editing (version 0 = AI original) ----------
@router.patch("/cases/{case_id}/transcript")
def edit_transcript(
    case_id: str, payload: TranscriptEdit, request: Request,
    user: User = Depends(require("case.assess")), db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    latest = db.scalar(
        select(Transcript).where(Transcript.case_id == case_id)
        .order_by(Transcript.version.desc())
    )
    if not latest:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No transcript to edit")
    new_version = latest.version + 1
    db.add(Transcript(
        case_id=case_id, version=new_version, language=latest.language,
        content=payload.content, segments=latest.segments,
        ai_model=latest.ai_model,
    ))
    record(db, user, "transcript", case_id, UPDATE,
           diff={"version": [latest.version, new_version]}, request=request)
    db.commit()
    return {"version": new_version}


# ---------- Analysis refinement loop ----------
@router.post("/cases/{case_id}/analysis/refine", status_code=202)
def refine_analysis(
    case_id: str, payload: RefineRequest, background_tasks: BackgroundTasks,
    user: User = Depends(require("case.assess")), db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    current = db.scalar(
        select(Analysis).where(Analysis.case_id == case_id, Analysis.is_selected.is_(True))
    )
    if not current:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No analysis to refine")
    max_version = db.scalar(
        select(func.max(Analysis.version)).where(Analysis.case_id == case_id)
    ) or 0
    if max_version >= 5:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Maximum 5 regenerations per case")

    transcript = db.scalar(
        select(Transcript).where(Transcript.case_id == case_id)
        .order_by(Transcript.version.desc())
    )
    patient = db.get(Patient, case.patient_id)

    new_version = max_version + 1
    background_tasks.add_task(
        _refine_analysis, case_id, current.id, new_version,
        payload.instruction, transcript.content if transcript else "",
        current.clinical_analysis or "", current.remedy_suggestions or "",
        f"{patient.first_name} {patient.last_name or ''}".strip() if patient else "patient",
        patient.age_years if patient else None,
        patient.gender if patient else None,
    )
    return {"version": new_version, "status": "refining"}


def _refine_analysis(
    case_id: str, parent_id: str, version: int, instruction: str,
    transcript: str, prev_analysis: str, prev_remedies: str,
    patient_name: str, age, gender: str,
):
    db = SessionLocal()
    try:
        refined_transcript = (
            f"{transcript}\n\n"
            f"--- Previous analysis ---\n{prev_analysis}\n\n"
            f"--- Previous remedy suggestions ---\n{prev_remedies}\n\n"
            f"--- Doctor's refinement instruction ---\n{instruction}"
        )
        a = analyze_transcript(refined_transcript, patient_name, age, gender)
        for row in db.scalars(
            select(Analysis).where(Analysis.case_id == case_id, Analysis.is_selected.is_(True))
        ).all():
            row.is_selected = False
        db.add(Analysis(
            case_id=case_id, version=version, parent_analysis_id=parent_id,
            refinement_instruction=instruction, is_selected=True,
            clinical_analysis=a.get("clinical_analysis"),
            remedy_suggestions=a.get("remedy_suggestions"),
            rubrics=a.get("rubrics"), miasm=a.get("miasm"),
            raw_response=a.get("raw_response"), ai_model=a.get("ai_model"),
        ))
        db.commit()
    finally:
        db.close()


@router.post("/cases/{case_id}/analysis/{version}/select")
def select_analysis_version(
    case_id: str, version: int,
    user: User = Depends(require("case.assess")), db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    target = db.scalar(
        select(Analysis).where(Analysis.case_id == case_id, Analysis.version == version)
    )
    if not target:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Analysis version not found")
    for row in db.scalars(
        select(Analysis).where(Analysis.case_id == case_id, Analysis.is_selected.is_(True))
    ).all():
        row.is_selected = False
    target.is_selected = True
    db.commit()
    return {"selected_version": version}


@router.post("/cases/{case_id}/analysis/{version}/feedback")
def analysis_feedback(
    case_id: str, version: int, payload: AnalysisFeedback,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    target = db.scalar(
        select(Analysis).where(Analysis.case_id == case_id, Analysis.version == version)
    )
    if not target:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Analysis version not found")
    return {"ok": True}


@router.get("/cases/{case_id}/analyses")
def list_analyses(
    case_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    rows = db.scalars(
        select(Analysis).where(Analysis.case_id == case_id).order_by(Analysis.version)
    ).all()
    return [AnalysisOut.model_validate(r) for r in rows]

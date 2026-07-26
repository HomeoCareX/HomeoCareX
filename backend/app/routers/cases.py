import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..ai import ai_configured, analyze_transcript, transcribe_audio
from ..config import settings
from ..database import SessionLocal, get_db
from ..deps import get_current_user, has_permission, require
from ..models import (
    Analysis, Case, CaseMedia, Clinic, Notification, Patient, Prescription,
    PrescriptionItem, Transcript, User,
)
from ..schemas import (
    AssessmentUpdate, CaseDetailOut, CaseMediaOut, CaseOut, PatientMiniOut,
    PrescriptionItemOut, PrescriptionOut, ReturnCase,
)

router = APIRouter(prefix="/v1", tags=["cases"])

AUDIO_EXTS = {".m4a", ".mp3", ".wav", ".webm", ".ogg", ".aac"}
ASSESSABLE_STATUSES = ("ai_ready", "in_assessment", "returned")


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
        items = db.scalars(
            select(PrescriptionItem)
            .where(PrescriptionItem.prescription_id == prescription.id)
            .order_by(PrescriptionItem.sort_order)
        ).all()
        p_out = PrescriptionOut.model_validate(prescription)
        p_out.items = [PrescriptionItemOut.model_validate(i) for i in items]
        out.prescription = p_out
    return out


@router.post("/patients/{patient_id}/cases", response_model=CaseOut, status_code=201)
def create_case(
    patient_id: str,
    user: User = Depends(require("case.record")),
    db: Session = Depends(get_db),
):
    patient = db.get(Patient, patient_id)
    if not patient or patient.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    case = Case(clinic_id=user.clinic_id, patient_id=patient_id, taken_by=user.id, status="draft")
    db.add(case)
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
def get_case(case_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    if user.role == "telecaller":
        patient = db.get(Patient, case.patient_id)
        if not patient or patient.assigned_telecaller_id != user.id:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Access denied")
    return _to_detail(db, case)


def _process_case(case_id: str, media_id: str) -> None:
    """Runs in a background task with its own DB session."""
    db = SessionLocal()
    try:
        case = db.get(Case, case_id)
        media = db.get(CaseMedia, media_id)
        if not case or not media:
            return
        case.status = "processing"
        db.commit()

        try:
            t = transcribe_audio(media.storage_path)
        except Exception as e:
            case.status = "failed"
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
            case.status = "failed"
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
        case.status = "ai_ready"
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
    case.status = "processing"
    case.error_message = None
    db.commit()
    background_tasks.add_task(_process_case, case_id, media.id)
    return {"status": "processing_queued"}


@router.put("/cases/{case_id}/assessment", response_model=CaseDetailOut)
def save_assessment(
    case_id: str, payload: AssessmentUpdate,
    user: User = Depends(require("case.assess")), db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    if case.status not in ASSESSABLE_STATUSES:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Case cannot be assessed in status {case.status}")

    case.assistant_comment = payload.assistant_comment
    if case.status == "ai_ready":
        case.status = "in_assessment"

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

    db.commit()
    db.refresh(case)
    return _to_detail(db, case)


@router.post("/cases/{case_id}/submit", response_model=CaseDetailOut)
def submit_case(
    case_id: str, user: User = Depends(require("case.assess")), db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    if case.status not in ("in_assessment", "returned"):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Save an assessment (comment or prescription) before submitting",
        )
    prescription = db.scalar(select(Prescription).where(Prescription.case_id == case_id))
    has_items = prescription and db.scalar(
        select(func.count()).select_from(PrescriptionItem).where(PrescriptionItem.prescription_id == prescription.id)
    )
    if not case.assistant_comment and not has_items:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Add an assessment comment or at least one remedy first")

    case.status = "submitted"
    case.submitted_at = _now()
    case.doctor_feedback = None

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
    case_id: str, user: User = Depends(require("case.approve")), db: Session = Depends(get_db),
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
    case.status = "finalized"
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
    db.commit()
    db.refresh(case)
    return _to_detail(db, case)


@router.post("/cases/{case_id}/return", response_model=CaseDetailOut)
def return_case(
    case_id: str, payload: ReturnCase,
    user: User = Depends(require("case.approve")), db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)
    if not case or case.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    if case.status != "submitted":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Case is {case.status}, not awaiting review")

    case.status = "returned"
    case.doctor_feedback = payload.feedback
    db.add(Notification(
        clinic_id=user.clinic_id, user_id=case.taken_by, type="case_returned",
        message=f"{user.name} returned a case with feedback: {payload.feedback[:120]}",
        entity_type="case", entity_id=case.id,
    ))
    db.commit()
    db.refresh(case)
    return _to_detail(db, case)

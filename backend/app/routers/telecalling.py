import os
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai import ai_configured, analyze_call, transcribe_audio
from ..config import settings
from ..database import SessionLocal, get_db
from ..deps import get_current_user, has_permission, require
from ..models import (
    Call, CallAnalysis, CallAssignment, Disease, Notification, Patient, User,
)
from ..reporting import IST, ist_today
from ..schemas import (
    CallAssignmentCreate, CallAssignmentOut, CallCreate, CallDetailOut,
    CallOut, LeadFieldsUpdate, PatientOut, SelfQueueCreate,
)

router = APIRouter(prefix="/v1", tags=["telecalling"])

# Phone call recorders produce these; Groq Whisper accepts all of them.
ALLOWED_AUDIO_EXT = {".m4a", ".mp3", ".mp4", ".wav", ".ogg", ".opus", ".webm", ".aac", ".flac"}
MAX_RECORDING_BYTES = 50 * 1024 * 1024


def _assignment_out(a: CallAssignment, patient: Patient) -> CallAssignmentOut:
    out = CallAssignmentOut.model_validate(a)
    out.patient = PatientOut.model_validate(patient)
    return out


@router.post("/call-assignments", status_code=201)
def create_assignments(
    payload: CallAssignmentCreate,
    user: User = Depends(require("call_list.create")),
    db: Session = Depends(get_db),
):
    telecaller = db.get(User, payload.telecaller_id)
    if not telecaller or telecaller.clinic_id != user.clinic_id or telecaller.role != "telecaller":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid telecaller")

    created, skipped = 0, 0
    for pid in payload.patient_ids:
        patient = db.get(Patient, pid)
        if not patient or patient.clinic_id != user.clinic_id:
            continue
        exists = db.scalar(
            select(CallAssignment).where(
                CallAssignment.patient_id == pid,
                CallAssignment.telecaller_id == payload.telecaller_id,
                CallAssignment.call_date == payload.call_date,
            )
        )
        if exists:
            skipped += 1
            continue
        
        # Update patient telecaller assignment
        patient.assigned_telecaller_id = payload.telecaller_id
        patient.patient_type = "online"

        db.add(CallAssignment(
            clinic_id=user.clinic_id, patient_id=pid, telecaller_id=payload.telecaller_id,
            assigned_by=user.id, call_date=payload.call_date,
        ))
        created += 1
    db.commit()
    return {"created": created, "skipped_duplicates": skipped}


@router.get("/call-assignments", response_model=list[CallAssignmentOut])
def list_assignments(
    call_date: Optional[date] = None, telecaller_id: Optional[str] = None,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    stmt = select(CallAssignment).where(CallAssignment.clinic_id == user.clinic_id)
    if user.role == "telecaller":
        stmt = stmt.where(CallAssignment.telecaller_id == user.id)
    elif telecaller_id:
        stmt = stmt.where(CallAssignment.telecaller_id == telecaller_id)
    if call_date:
        stmt = stmt.where(CallAssignment.call_date == call_date)
    stmt = stmt.order_by(CallAssignment.status, CallAssignment.priority)
    rows = db.scalars(stmt).all()
    out = []
    for a in rows:
        patient = db.get(Patient, a.patient_id)
        if patient:
            out.append(_assignment_out(a, patient))
    return out


@router.get("/my/calls", response_model=list[CallAssignmentOut])
def my_calls_today(
    call_date: Optional[date] = None,
    user: User = Depends(require("call.upload")), db: Session = Depends(get_db),
):
    d = call_date or ist_today()
    stmt = (
        select(CallAssignment)
        .where(CallAssignment.telecaller_id == user.id, CallAssignment.call_date == d)
        .order_by(CallAssignment.status, CallAssignment.priority)
    )
    rows = db.scalars(stmt).all()
    out = []
    for a in rows:
        patient = db.get(Patient, a.patient_id)
        if patient:
            out.append(_assignment_out(a, patient))
    return out


@router.get("/my/schedule")
def my_schedule(
    days: int = 14,
    user: User = Depends(require("call.upload")), db: Session = Depends(get_db),
):
    """Per-day counts for everything scheduled to me from today onward.

    `/my/calls` answers a single date, so a list built for tomorrow was invisible
    to the telecaller until tomorrow arrived — they had no way to know work was
    waiting. This is the forward view that makes a scheduled list discoverable.
    """
    days = max(1, min(days, 60))
    today = ist_today()
    horizon = today + timedelta(days=days)
    rows = db.scalars(
        select(CallAssignment)
        .where(
            CallAssignment.telecaller_id == user.id,
            CallAssignment.call_date >= today,
            CallAssignment.call_date <= horizon,
            CallAssignment.status != "cancelled",
        )
        .order_by(CallAssignment.call_date)
    ).all()

    by_date: dict[date, dict] = {}
    for a in rows:
        slot = by_date.setdefault(
            a.call_date,
            {"call_date": a.call_date, "total": 0, "pending": 0, "done": 0},
        )
        slot["total"] += 1
        if a.status == "pending":
            slot["pending"] += 1
        else:
            slot["done"] += 1
    return list(by_date.values())


@router.post("/my/call-queue", status_code=201)
def add_to_my_queue(
    payload: SelfQueueCreate,
    user: User = Depends(require("call.upload")), db: Session = Depends(get_db),
):
    """A telecaller queues a lead for themselves on a chosen date.

    Leads also arrive from a walk-in enquiry the telecaller took themselves, so
    they must be able to schedule their own follow-up without waiting for a
    receptionist to build the list.
    """
    patient = db.get(Patient, payload.patient_id)
    if not patient or patient.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")

    exists = db.scalar(
        select(CallAssignment).where(
            CallAssignment.patient_id == payload.patient_id,
            CallAssignment.telecaller_id == user.id,
            CallAssignment.call_date == payload.call_date,
        )
    )
    if exists:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Already in your queue for that date"
        )

    patient.assigned_telecaller_id = user.id
    patient.patient_type = "online"
    a = CallAssignment(
        clinic_id=user.clinic_id, patient_id=payload.patient_id,
        telecaller_id=user.id, assigned_by=user.id, call_date=payload.call_date,
    )
    db.add(a)
    db.commit()
    db.refresh(a)
    return _assignment_out(a, patient)


@router.patch("/call-assignments/{assignment_id}", response_model=CallAssignmentOut)
def update_assignment(
    assignment_id: str, telecaller_id: Optional[str] = None, call_date: Optional[date] = None,
    cancel: bool = False,
    user: User = Depends(require("call_list.create")), db: Session = Depends(get_db),
):
    a = db.get(CallAssignment, assignment_id)
    if not a or a.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Assignment not found")
    if cancel:
        a.status = "cancelled"
    if telecaller_id:
        a.telecaller_id = telecaller_id
        patient = db.get(Patient, a.patient_id)
        if patient:
            patient.assigned_telecaller_id = telecaller_id
            patient.patient_type = "online"
    if call_date:
        a.call_date = call_date
    db.commit()
    db.refresh(a)
    patient = db.get(Patient, a.patient_id)
    return _assignment_out(a, patient)


@router.get("/patients/{patient_id}/calls", response_model=list[CallOut])
def lead_call_history(
    patient_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    patient = db.get(Patient, patient_id)
    if not patient or patient.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    stmt = select(Call).where(Call.patient_id == patient_id)
    if user.role == "telecaller":
        stmt = stmt.where(Call.telecaller_id == user.id)
    stmt = stmt.order_by(Call.created_at.desc())
    return db.scalars(stmt).all()


@router.patch("/leads/{patient_id}", response_model=PatientOut)
def update_lead_fields(
    patient_id: str, payload: LeadFieldsUpdate,
    user: User = Depends(require("call.upload")), db: Session = Depends(get_db),
):
    patient = db.get(Patient, patient_id)
    if not patient or patient.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    owns = db.scalar(
        select(CallAssignment).where(
            CallAssignment.patient_id == patient_id, CallAssignment.telecaller_id == user.id,
        )
    )
    if not owns:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This lead isn't assigned to you")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(patient, k, v)
    db.commit()
    db.refresh(patient)
    return patient


@router.post("/calls", response_model=CallOut, status_code=201)
def log_call(
    payload: CallCreate, user: User = Depends(require("call.upload")), db: Session = Depends(get_db)
):
    if payload.outcome == "connected" and not payload.onboarding_decision:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "onboarding_decision is required when outcome=connected")

    called_at = payload.called_at or datetime.now(timezone.utc)
    if called_at.tzinfo is None:
        # A naive timestamp is the telecaller's own wall clock, which is IST —
        # reading it as UTC would put every call 5:30 into the "future".
        called_at = called_at.replace(tzinfo=IST)
    # A minute of slack absorbs clock skew between the phone and the server.
    if called_at > datetime.now(timezone.utc) + timedelta(minutes=1):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "called_at cannot be in the future")

    # Convert to UTC before saving to database to keep all stored times in UTC.
    called_at = called_at.astimezone(timezone.utc)

    if payload.assignment_id:
        assignment = db.get(CallAssignment, payload.assignment_id)
        if (not assignment or assignment.clinic_id != user.clinic_id
                or assignment.telecaller_id != user.id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Assignment not found")
    else:
        # No list entry: anchor the call to the assignment for the day it actually
        # happened, opening one if the telecaller never had that lead on a list.
        patient = db.get(Patient, payload.patient_id)
        if not patient or patient.clinic_id != user.clinic_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
        call_day = called_at.astimezone(IST).date()
        assignment = db.scalar(
            select(CallAssignment).where(
                CallAssignment.patient_id == patient.id,
                CallAssignment.telecaller_id == user.id,
                CallAssignment.call_date == call_day,
            )
        )
        if not assignment:
            assignment = CallAssignment(
                clinic_id=user.clinic_id, patient_id=patient.id,
                telecaller_id=user.id, assigned_by=user.id, call_date=call_day,
            )
            db.add(assignment)
            db.flush()
            patient.assigned_telecaller_id = user.id
            patient.patient_type = "online"

    call = Call(
        clinic_id=user.clinic_id, assignment_id=assignment.id, patient_id=assignment.patient_id,
        telecaller_id=user.id, outcome=payload.outcome,
        onboarding_decision=payload.onboarding_decision, decision_note=payload.decision_note,
        disease_id=payload.disease_id, called_at=called_at,
    )
    db.add(call)
    assignment.status = "done"

    patient = db.get(Patient, assignment.patient_id)
    if payload.onboarding_decision == "yes":
        patient.patient_status = "onboarded"
        receptionists = db.scalars(
            select(User).where(User.clinic_id == user.clinic_id, User.role == "receptionist", User.is_active.is_(True))
        ).all()
        for r in receptionists:
            db.add(Notification(
                clinic_id=user.clinic_id, user_id=r.id, type="lead_onboarded",
                message=f"{patient.first_name} {patient.last_name or ''} was onboarded by {user.name} — book their first consultation.",
                entity_type="patient", entity_id=patient.id,
            ))
    elif payload.reschedule_date:
        exists = db.scalar(
            select(CallAssignment).where(
                CallAssignment.patient_id == assignment.patient_id,
                CallAssignment.telecaller_id == user.id,
                CallAssignment.call_date == payload.reschedule_date,
            )
        )
        if not exists:
            db.add(CallAssignment(
                clinic_id=user.clinic_id, patient_id=assignment.patient_id, telecaller_id=user.id,
                assigned_by=user.id, call_date=payload.reschedule_date,
            ))
        assignment.status = "rescheduled"
        # Recorded so the 00:05 roll-forward job can recreate the assignment if
        # this immediate insert was skipped (e.g. one already existed and was
        # later cancelled).
        assignment.rescheduled_to = payload.reschedule_date

    db.commit()
    db.refresh(call)
    return call


def _call_media_dir(clinic_id: str, call_id: str) -> str:
    path = os.path.join(settings.media_dir, clinic_id, "calls", call_id)
    os.makedirs(path, exist_ok=True)
    return path


def process_call(call_id: str) -> None:
    db = SessionLocal()
    try:
        call = db.get(Call, call_id)
        if not call or not call.recording_path:
            return
        call.processing_status = "transcribing"
        db.commit()

        try:
            t = transcribe_audio(call.recording_path)
        except Exception as e:
            call.processing_status = "failed"
            call.error_message = str(e)
            db.commit()
            return

        call.processing_status = "analyzing"
        db.commit()

        patient = db.get(Patient, call.patient_id)
        disease_name = None
        if patient and patient.primary_disease_id:
            d = db.get(Disease, patient.primary_disease_id)
            disease_name = d.name if d else None

        try:
            a = analyze_call(
                t["content"],
                f"{patient.first_name} {patient.last_name or ''}".strip() if patient else "the lead",
                disease_name, call.outcome, call.onboarding_decision or "",
            )
        except Exception as e:
            call.processing_status = "failed"
            call.error_message = str(e)
            db.commit()
            return

        # call_analyses.call_id is unique, so a re-upload or a retry must replace
        # the previous analysis rather than insert a second one.
        prior = db.scalar(select(CallAnalysis).where(CallAnalysis.call_id == call_id))
        if prior:
            db.delete(prior)
            db.flush()
        db.add(CallAnalysis(
            call_id=call_id, transcript=t["content"], segments=t.get("segments"),
            scores=a.get("scores"), good_moments=a.get("good_moments"),
            game_changer_lines=a.get("game_changer_lines"), mistakes=a.get("mistakes"),
            missed_opportunities=a.get("missed_opportunities"),
            conversion_prediction=a.get("conversion_prediction"),
            conversion_reason=a.get("conversion_reason"), ai_model=a.get("ai_model"),
        ))
        call.processing_status = "done"
        db.commit()
    finally:
        db.close()


@router.post("/calls/{call_id}/recording", status_code=202)
def upload_call_recording(
    call_id: str, file: UploadFile, background_tasks: BackgroundTasks,
    user: User = Depends(require("call.upload")), db: Session = Depends(get_db),
):
    call = db.get(Call, call_id)
    if not call or call.clinic_id != user.clinic_id or call.telecaller_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Call not found")

    ext = os.path.splitext(file.filename or "")[1].lower() or ".m4a"
    if ext not in ALLOWED_AUDIO_EXT:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Unsupported audio type '{ext}'. Use one of: {', '.join(sorted(ALLOWED_AUDIO_EXT))}",
        )
    dest_dir = _call_media_dir(user.clinic_id, call_id)
    dest_path = os.path.join(dest_dir, f"{uuid.uuid4()}{ext}")
    data = file.file.read()
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Empty file")
    # A phone call recording is a few MB; the cap stops one bad upload from
    # filling the disk (the whole body is already buffered in memory here).
    if len(data) > MAX_RECORDING_BYTES:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"Recording is larger than {MAX_RECORDING_BYTES // (1024 * 1024)} MB",
        )
    with open(dest_path, "wb") as f:
        f.write(data)

    # Replacing an earlier recording leaves the old file orphaned on disk.
    old_path = call.recording_path
    call.recording_path = dest_path
    call.recording_mime = file.content_type
    call.processing_status = "pending"
    call.error_message = None
    db.commit()
    if old_path and old_path != dest_path and os.path.isfile(old_path):
        try:
            os.remove(old_path)
        except OSError:
            pass  # A stale file is not worth failing the upload over.

    background_tasks.add_task(process_call, call_id)
    return {"call_id": call_id, "status": "processing_queued"}


@router.post("/calls/{call_id}/reanalyse", status_code=202)
def reanalyse_call(
    call_id: str, background_tasks: BackgroundTasks,
    user: User = Depends(require("call.upload")), db: Session = Depends(get_db),
):
    """Re-run transcription and coaching on the recording already on file.

    Needed after a failed run, and after an API key is configured — the analysis
    stored while running in mock mode is otherwise permanent.
    """
    call = db.get(Call, call_id)
    if not call or call.clinic_id != user.clinic_id or call.telecaller_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Call not found")
    if not call.recording_path or not os.path.isfile(call.recording_path):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This call has no recording to analyse")

    call.processing_status = "pending"
    call.error_message = None
    db.commit()
    background_tasks.add_task(process_call, call_id)
    return {"call_id": call_id, "status": "processing_queued"}


@router.get("/calls/{call_id}", response_model=CallDetailOut)
def get_call(call_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    call = db.get(Call, call_id)
    if not call or call.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Call not found")
    if user.role == "telecaller" and call.telecaller_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not your call")
    elif user.role != "telecaller" and not has_permission(db, user, "telecall.view_all"):
        # §2 matrix: transcripts + call analysis are doctors-only. Receptionists
        # build call lists but must never read the coaching/clinical content.
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot view call analysis")

    out = CallDetailOut.model_validate(call)
    out.analysis = db.scalar(select(CallAnalysis).where(CallAnalysis.call_id == call_id))
    out.ai_mock_mode = not ai_configured()
    return out


@router.get("/calls/{call_id}/recording/file")
def get_call_recording(
    call_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    call = db.get(Call, call_id)
    if not call or call.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Call not found")
    if user.role == "telecaller" and call.telecaller_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not your call")
    if user.role != "telecaller" and not has_permission(db, user, "telecall.view_all"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot listen to call recordings")
    if not call.recording_path or not os.path.exists(call.recording_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No recording")
    return FileResponse(call.recording_path, media_type=call.recording_mime or "application/octet-stream")

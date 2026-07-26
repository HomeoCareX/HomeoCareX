from datetime import date
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, has_permission, require
from ..models import Call, CallAssignment, Case, Clinic, Disease, Patient, User
from ..reporting import ist_today
from ..schemas import DiseaseOut, PatientCreate, PatientOut, PatientUpdate

router = APIRouter(prefix="/v1", tags=["patients"])


def _next_patient_code(db: Session, clinic: Clinic) -> str:
    count = db.scalar(
        select(func.count()).select_from(Patient).where(Patient.clinic_id == clinic.id)
    )
    return f"{clinic.case_prefix}-P-{count + 1:06d}"


@router.get("/diseases", response_model=list[DiseaseOut])
def list_diseases(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Disease).where(
            Disease.is_active.is_(True),
            or_(Disease.clinic_id.is_(None), Disease.clinic_id == user.clinic_id),
        ).order_by(Disease.name)
    ).all()
    return rows


@router.get("/patients", response_model=list[PatientOut])
def list_patients(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    q: Optional[str] = Query(default=None, description="search name or phone"),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    limit: int = Query(default=50, le=200),
    offset: int = 0,
):
    stmt = select(Patient).where(Patient.clinic_id == user.clinic_id, Patient.is_active.is_(True))
    if user.role == "telecaller":
        stmt = stmt.where(Patient.assigned_telecaller_id == user.id)
    elif user.role == "assistant_doctor":
        # Assistant doctors see only patients assigned to them (§2 matrix: "own/assigned only")
        stmt = stmt.where(Patient.assigned_doctor_id == user.id)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            or_(
                Patient.first_name.ilike(like),
                Patient.last_name.ilike(like),
                Patient.phone.ilike(like),
                Patient.patient_code.ilike(like),
            )
        )
    if status_filter:
        stmt = stmt.where(Patient.patient_status == status_filter)
    stmt = stmt.order_by(Patient.created_at.desc()).limit(limit).offset(offset)
    return db.scalars(stmt).all()


@router.post("/patients", response_model=PatientOut, status_code=201)
def create_patient(
    payload: PatientCreate,
    user: User = Depends(require("patient.add")),
    db: Session = Depends(get_db),
):
    if not payload.dob and payload.age_years is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Provide date of birth or age")
    
    # Verify assigned telecaller if provided
    if payload.assigned_telecaller_id:
        tc = db.get(User, payload.assigned_telecaller_id)
        if not tc or tc.clinic_id != user.clinic_id or tc.role != "telecaller" or not tc.is_active:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or inactive assigned telecaller")

    # Verify assigned doctor if provided
    if payload.assigned_doctor_id:
        doc = db.get(User, payload.assigned_doctor_id)
        doctor_roles = ("main_doctor", "senior_doctor", "assistant_doctor")
        if not doc or doc.clinic_id != user.clinic_id or doc.role not in doctor_roles or not doc.is_active:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or inactive assigned doctor")

    # duplicate check on phone
    dup = db.scalar(
        select(Patient).where(
            Patient.clinic_id == user.clinic_id,
            Patient.phone == payload.phone,
            Patient.is_active.is_(True),
        )
    )
    if dup:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"A patient with this phone already exists ({dup.patient_code}). Use merge tool.",
        )
    clinic = db.get(Clinic, user.clinic_id)
    
    # Automatically determine status based on patient type
    status_val = payload.patient_status
    if payload.patient_type == "online" and payload.patient_status == "active":
        status_val = "lead"
    elif payload.patient_type == "clinic" and payload.patient_status == "lead":
        status_val = "active"

    patient = Patient(
        clinic_id=user.clinic_id,
        patient_code=_next_patient_code(db, clinic),
        first_name=payload.first_name,
        last_name=payload.last_name,
        gender=payload.gender,
        dob=payload.dob,
        age_years=payload.age_years,
        phone=payload.phone,
        alt_phone=payload.alt_phone,
        email=payload.email,
        address=payload.address,
        city=payload.city,
        pincode=payload.pincode,
        blood_group=payload.blood_group,
        allergies=payload.allergies,
        chronic_conditions=payload.chronic_conditions,
        current_medications=payload.current_medications,
        family_history=payload.family_history,
        referred_by=payload.referred_by,
        assigned_doctor_id=payload.assigned_doctor_id,
        assigned_telecaller_id=payload.assigned_telecaller_id,
        patient_type=payload.patient_type,
        abha_id=payload.abha_id,
        consent_recording=payload.consent_recording,
        patient_status=status_val,
        primary_disease_id=payload.primary_disease_id,
        lead_source=payload.lead_source,
        lead_notes=payload.lead_notes,
    )
    db.add(patient)
    db.flush()

    # Automatically create call assignment for today if it is an online patient and telecaller is assigned
    if patient.patient_type == "online" and patient.assigned_telecaller_id:
        today_date = ist_today()
        exists = db.scalar(
            select(CallAssignment).where(
                CallAssignment.patient_id == patient.id,
                CallAssignment.telecaller_id == patient.assigned_telecaller_id,
                CallAssignment.call_date == today_date,
            )
        )
        if not exists:
            db.add(CallAssignment(
                clinic_id=user.clinic_id,
                patient_id=patient.id,
                telecaller_id=patient.assigned_telecaller_id,
                assigned_by=user.id,
                call_date=today_date,
            ))
            
    db.commit()
    db.refresh(patient)
    return patient


@router.get("/patients/{patient_id}", response_model=PatientOut)
def get_patient(
    patient_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    p = db.get(Patient, patient_id)
    if not p or p.clinic_id != user.clinic_id or not p.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    if user.role == "telecaller" and p.assigned_telecaller_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Access denied")
    if user.role == "assistant_doctor" and p.assigned_doctor_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Access denied")
    return p


@router.patch("/patients/{patient_id}", response_model=PatientOut)
def update_patient(
    patient_id: str,
    payload: PatientUpdate,
    user: User = Depends(require("patient.edit")),
    db: Session = Depends(get_db),
):
    p = db.get(Patient, patient_id)
    if not p or p.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    
    if user.role == "telecaller" and p.assigned_telecaller_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Access denied")

    # Verify assigned telecaller if modified
    if payload.assigned_telecaller_id:
        tc = db.get(User, payload.assigned_telecaller_id)
        if not tc or tc.clinic_id != user.clinic_id or tc.role != "telecaller" or not tc.is_active:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or inactive assigned telecaller")

    # Update fields
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(p, k, v)
        
    db.flush()

    # Automatically create call assignment for today if it is an online patient and telecaller is assigned
    if p.patient_type == "online" and p.assigned_telecaller_id:
        today_date = ist_today()
        exists = db.scalar(
            select(CallAssignment).where(
                CallAssignment.patient_id == p.id,
                CallAssignment.telecaller_id == p.assigned_telecaller_id,
                CallAssignment.call_date == today_date,
            )
        )
        if not exists:
            db.add(CallAssignment(
                clinic_id=user.clinic_id,
                patient_id=p.id,
                telecaller_id=p.assigned_telecaller_id,
                assigned_by=user.id,
                call_date=today_date,
            ))

    db.commit()
    db.refresh(p)
    return p


@router.delete("/patients/{patient_id}", status_code=204)
def delete_patient(
    patient_id: str,
    user: User = Depends(require("patient.delete")),
    db: Session = Depends(get_db),
):
    p = db.get(Patient, patient_id)
    if not p or p.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    p.is_active = False  # soft delete
    db.commit()


@router.get("/patients/{patient_id}/timeline")
def patient_timeline(
    patient_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """Everything that has happened to this patient, newest first (§3.6).

    One row per consultation plus one per telecall, so the doctor sees the whole
    journey — first phone enquiry through to finalized case — in one list.
    """
    p = db.get(Patient, patient_id)
    if not p or p.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found")
    if user.role == "telecaller" and p.assigned_telecaller_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Access denied")
    if user.role == "assistant_doctor" and p.assigned_doctor_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Access denied")

    cases = db.scalars(
        select(Case).where(Case.patient_id == patient_id).order_by(Case.created_at.desc())
    ).all()
    events = [{
        "kind": "case", "id": c.id, "at": c.created_at,
        "status": c.status, "case_number": c.case_number,
        "summary": c.chief_complaint_summary,
    } for c in cases]

    # Receptionists may see that calls happened but not their coaching content.
    if user.role != "receptionist":
        calls = db.scalars(
            select(Call).where(Call.patient_id == patient_id).order_by(Call.called_at.desc())
        ).all()
        events += [{
            "kind": "call", "id": c.id, "at": c.called_at,
            "outcome": c.outcome, "onboarding_decision": c.onboarding_decision,
            "summary": c.decision_note,
        } for c in calls]

    events.sort(key=lambda e: e["at"], reverse=True)
    return {"patient_id": patient_id, "events": events,
            "cases": [{"id": c.id, "status": c.status, "case_number": c.case_number,
                       "created_at": c.created_at} for c in cases]}

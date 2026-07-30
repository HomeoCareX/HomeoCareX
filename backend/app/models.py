from typing import Optional

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base, GUID, gen_uuid


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now_utc, onupdate=now_utc
    )


class Clinic(Base, TimestampMixin):
    __tablename__ = "clinics"
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[Optional[str]] = mapped_column(Text)
    city: Mapped[Optional[str]] = mapped_column(String(100))
    state: Mapped[Optional[str]] = mapped_column(String(100))
    pincode: Mapped[Optional[str]] = mapped_column(String(10))
    phone: Mapped[str] = mapped_column(String(15), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(255))
    registration_no: Mapped[Optional[str]] = mapped_column(String(100))
    logo_url: Mapped[Optional[str]] = mapped_column(Text)
    case_prefix: Mapped[str] = mapped_column(String(10), nullable=False, default="CLN")
    timings: Mapped[Optional[dict]] = mapped_column(JSON)
    subscription_plan: Mapped[str] = mapped_column(String(30), default="free")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    users: Mapped[list["User"]] = relationship(back_populates="clinic")


class User(Base, TimestampMixin):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("clinic_id", "phone", name="uq_user_clinic_phone"),)
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    clinic_id: Mapped[str] = mapped_column(GUID, ForeignKey("clinics.id"), nullable=False)
    phone: Mapped[str] = mapped_column(String(15), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(30), nullable=False)
    role_level: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    qualification: Mapped[Optional[str]] = mapped_column(String(255))
    council_reg_no: Mapped[Optional[str]] = mapped_column(String(100))
    specialization: Mapped[Optional[str]] = mapped_column(String(255))
    pin_hash: Mapped[Optional[str]] = mapped_column(String(255))
    signature_url: Mapped[Optional[str]] = mapped_column(Text)
    photo_url: Mapped[Optional[str]] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    invited_by: Mapped[Optional[str]] = mapped_column(GUID, ForeignKey("users.id"))
    invite_code: Mapped[Optional[str]] = mapped_column(String(12))
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    failed_pin_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    clinic: Mapped["Clinic"] = relationship(back_populates="users")


class RolePermission(Base, TimestampMixin):
    __tablename__ = "role_permissions"
    __table_args__ = (
        UniqueConstraint("clinic_id", "role", "permission", name="uq_role_perm"),
    )
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    clinic_id: Mapped[str] = mapped_column(GUID, ForeignKey("clinics.id"), nullable=False)
    role: Mapped[str] = mapped_column(String(30), nullable=False)
    permission: Mapped[str] = mapped_column(String(60), nullable=False)
    allowed: Mapped[bool] = mapped_column(Boolean, default=False)


class Disease(Base, TimestampMixin):
    __tablename__ = "diseases"
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    name_gu: Mapped[Optional[str]] = mapped_column(String(150))
    category: Mapped[Optional[str]] = mapped_column(String(50))
    clinic_id: Mapped[Optional[str]] = mapped_column(GUID, ForeignKey("clinics.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Patient(Base, TimestampMixin):
    __tablename__ = "patients"
    __table_args__ = (
        UniqueConstraint("clinic_id", "patient_code", name="uq_patient_code"),
        # The patient list and every funnel/stats query filters on exactly this
        # pair; without it they degrade to a full scan as the clinic grows.
        Index("ix_patient_clinic_status", "clinic_id", "patient_status"),
        Index("ix_patient_clinic_phone", "clinic_id", "phone"),
    )
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    clinic_id: Mapped[str] = mapped_column(GUID, ForeignKey("clinics.id"), nullable=False)
    patient_code: Mapped[str] = mapped_column(String(30), nullable=False)
    first_name: Mapped[str] = mapped_column(String(120), nullable=False)
    last_name: Mapped[Optional[str]] = mapped_column(String(120))
    gender: Mapped[Optional[str]] = mapped_column(String(10))
    dob: Mapped[Optional[Date]] = mapped_column(Date)
    age_years: Mapped[Optional[int]] = mapped_column(SmallInteger)
    phone: Mapped[str] = mapped_column(String(15), nullable=False)
    alt_phone: Mapped[Optional[str]] = mapped_column(String(15))
    email: Mapped[Optional[str]] = mapped_column(String(255))
    address: Mapped[Optional[str]] = mapped_column(Text)
    city: Mapped[Optional[str]] = mapped_column(String(100))
    pincode: Mapped[Optional[str]] = mapped_column(String(10))
    blood_group: Mapped[Optional[str]] = mapped_column(String(5))
    allergies: Mapped[Optional[str]] = mapped_column(Text)
    chronic_conditions: Mapped[Optional[str]] = mapped_column(Text)
    current_medications: Mapped[Optional[str]] = mapped_column(Text)
    family_history: Mapped[Optional[str]] = mapped_column(Text)
    referred_by: Mapped[Optional[str]] = mapped_column(String(255))
    assigned_doctor_id: Mapped[Optional[str]] = mapped_column(GUID, ForeignKey("users.id"))
    assigned_telecaller_id: Mapped[Optional[str]] = mapped_column(GUID, ForeignKey("users.id"))
    patient_type: Mapped[str] = mapped_column(String(20), nullable=False, default="clinic")
    abha_id: Mapped[Optional[str]] = mapped_column(String(20))
    consent_recording: Mapped[bool] = mapped_column(Boolean, default=False)
    photo_url: Mapped[Optional[str]] = mapped_column(Text)
    patient_status: Mapped[str] = mapped_column(String(15), nullable=False, default="lead")
    primary_disease_id: Mapped[Optional[str]] = mapped_column(GUID, ForeignKey("diseases.id"))
    lead_source: Mapped[Optional[str]] = mapped_column(String(30), index=True)
    lead_notes: Mapped[Optional[str]] = mapped_column(Text)
    # Why a lead did not convert, from a fixed taxonomy — free text here would
    # make the "what should we fix" report unanswerable. See DROP_REASONS.
    drop_reason: Mapped[Optional[str]] = mapped_column(String(30), index=True)
    drop_reason_note: Mapped[Optional[str]] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


# Fixed taxonomy so "why are we losing leads" is a group-by, not a text search.
DROP_REASONS = (
    "cost",
    "distance",
    "spouse_family",
    "trying_allopathy",
    "not_interested",
    "unreachable",
    "went_elsewhere",
    "other",
)

# Where the lead came from — used by the lead-source ROI report.
LEAD_SOURCES = (
    "walk_in",
    # An enquiry that arrived as a phone call — the channel a telecaller-run
    # clinic books most of its first appointments from.
    "phone_enquiry",
    "referral",
    "camp",
    "online_ad",
    "social_media",
    "google",
    "existing_patient",
    "other",
)


class OtpCode(Base, TimestampMixin):
    __tablename__ = "otp_codes"
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    phone: Mapped[str] = mapped_column(String(15), nullable=False, index=True)
    code_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    purpose: Mapped[str] = mapped_column(String(20), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    attempts: Mapped[int] = mapped_column(SmallInteger, default=0)


class RefreshToken(Base, TimestampMixin):
    __tablename__ = "refresh_tokens"
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    user_id: Mapped[str] = mapped_column(GUID, ForeignKey("users.id"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    device_info: Mapped[Optional[str]] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class Case(Base, TimestampMixin):
    __tablename__ = "cases"
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    clinic_id: Mapped[str] = mapped_column(GUID, ForeignKey("clinics.id"), nullable=False)
    patient_id: Mapped[str] = mapped_column(GUID, ForeignKey("patients.id"), nullable=False)
    case_number: Mapped[Optional[str]] = mapped_column(String(30))
    case_type: Mapped[str] = mapped_column(String(20), nullable=False, default="new")
    parent_case_id: Mapped[Optional[str]] = mapped_column(GUID, ForeignKey("cases.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    taken_by: Mapped[str] = mapped_column(GUID, ForeignKey("users.id"), nullable=False)
    reviewed_by: Mapped[Optional[str]] = mapped_column(GUID, ForeignKey("users.id"))
    chief_complaint_summary: Mapped[Optional[str]] = mapped_column(Text)
    assistant_comment: Mapped[Optional[str]] = mapped_column(Text)
    doctor_feedback: Mapped[Optional[str]] = mapped_column(Text)
    error_message: Mapped[Optional[str]] = mapped_column(Text)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    version: Mapped[int] = mapped_column(SmallInteger, default=1)
    submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    finalized_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    # --- Follow-up engine -------------------------------------------------
    # When the doctor wants this patient back. Drives the "due for follow-up"
    # queue and the reminder job; set while writing the prescription.
    next_visit_date: Mapped[Optional[Date]] = mapped_column(Date, index=True)
    # Generated on approval, relative to settings.media_dir.
    pdf_url: Mapped[Optional[str]] = mapped_column(Text)

    # --- Outcome tracking -------------------------------------------------
    # Recorded on a FOLLOW-UP case and describes how the patient responded to
    # the PARENT case's prescription. One of OUTCOME_CHOICES. This is the
    # training signal that makes remedy analytics possible, so it lives on the
    # case rather than in a free-text note.
    outcome: Mapped[Optional[str]] = mapped_column(String(30), index=True)
    outcome_note: Mapped[Optional[str]] = mapped_column(Text)
    outcome_recorded_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    outcome_recorded_by: Mapped[Optional[str]] = mapped_column(GUID, ForeignKey("users.id"))


# better / same / worse / aggravation-then-better, per Kent's observations on
# the second prescription. `not_assessed` keeps "we asked and could not tell"
# distinguishable from "nobody asked" (NULL).
OUTCOME_CHOICES = (
    "better",
    "same",
    "worse",
    "aggravation_then_better",
    "not_assessed",
)


class CaseMedia(Base, TimestampMixin):
    __tablename__ = "case_media"
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    case_id: Mapped[str] = mapped_column(GUID, ForeignKey("cases.id"), nullable=False)
    media_type: Mapped[str] = mapped_column(String(10), nullable=False)  # audio / video
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    mime_type: Mapped[Optional[str]] = mapped_column(String(80))
    size_bytes: Mapped[Optional[int]] = mapped_column(Integer)
    duration_seconds: Mapped[Optional[int]] = mapped_column(Integer)


class Transcript(Base, TimestampMixin):
    __tablename__ = "transcripts"
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    case_id: Mapped[str] = mapped_column(GUID, ForeignKey("cases.id"), nullable=False)
    version: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    language: Mapped[str] = mapped_column(String(10), default="gu")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    segments: Mapped[Optional[list]] = mapped_column(JSON)
    ai_model: Mapped[Optional[str]] = mapped_column(String(60))


class Analysis(Base, TimestampMixin):
    __tablename__ = "analyses"
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    case_id: Mapped[str] = mapped_column(GUID, ForeignKey("cases.id"), nullable=False)
    version: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    parent_analysis_id: Mapped[Optional[str]] = mapped_column(GUID, ForeignKey("analyses.id"))
    refinement_instruction: Mapped[Optional[str]] = mapped_column(Text)
    prompt_template_id: Mapped[Optional[str]] = mapped_column(GUID)
    is_selected: Mapped[bool] = mapped_column(Boolean, default=True)
    feedback: Mapped[Optional[int]] = mapped_column(SmallInteger)  # 1=thumbsup, -1=thumbsdown
    feedback_reason: Mapped[Optional[str]] = mapped_column(Text)
    clinical_analysis: Mapped[Optional[str]] = mapped_column(Text)
    remedy_suggestions: Mapped[Optional[str]] = mapped_column(Text)
    rubrics: Mapped[Optional[list]] = mapped_column(JSON)
    miasm: Mapped[Optional[str]] = mapped_column(String(30))
    raw_response: Mapped[Optional[dict]] = mapped_column(JSON)
    kb_sources: Mapped[Optional[list]] = mapped_column(JSON)
    ai_model: Mapped[Optional[str]] = mapped_column(String(60))
    tokens_used: Mapped[Optional[int]] = mapped_column(Integer)


class Prescription(Base, TimestampMixin):
    __tablename__ = "prescriptions"
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    case_id: Mapped[str] = mapped_column(GUID, ForeignKey("cases.id"), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(15), nullable=False, default="draft")  # draft / approved
    written_by: Mapped[str] = mapped_column(GUID, ForeignKey("users.id"), nullable=False)
    approved_by: Mapped[Optional[str]] = mapped_column(GUID, ForeignKey("users.id"))
    general_advice: Mapped[Optional[str]] = mapped_column(Text)


class PrescriptionItem(Base, TimestampMixin):
    __tablename__ = "prescription_items"
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    prescription_id: Mapped[str] = mapped_column(GUID, ForeignKey("prescriptions.id"), nullable=False)
    remedy_name: Mapped[str] = mapped_column(String(255), nullable=False)
    potency: Mapped[Optional[str]] = mapped_column(String(20))
    dose_form: Mapped[Optional[str]] = mapped_column(String(30))
    quantity: Mapped[Optional[str]] = mapped_column(String(50))
    frequency: Mapped[Optional[str]] = mapped_column(String(50))
    duration: Mapped[Optional[str]] = mapped_column(String(50))
    instructions: Mapped[Optional[str]] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0)


class Notification(Base, TimestampMixin):
    __tablename__ = "notifications"
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    clinic_id: Mapped[str] = mapped_column(GUID, ForeignKey("clinics.id"), nullable=False)
    user_id: Mapped[str] = mapped_column(GUID, ForeignKey("users.id"), nullable=False)
    type: Mapped[str] = mapped_column(String(30), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    entity_type: Mapped[Optional[str]] = mapped_column(String(30))
    entity_id: Mapped[Optional[str]] = mapped_column(GUID)
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class CallAssignment(Base, TimestampMixin):
    __tablename__ = "call_assignments"
    __table_args__ = (
        UniqueConstraint("patient_id", "telecaller_id", "call_date", name="uq_call_assignment"),
        Index("ix_assignment_tc_date_status", "telecaller_id", "call_date", "status"),
    )
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    clinic_id: Mapped[str] = mapped_column(GUID, ForeignKey("clinics.id"), nullable=False)
    patient_id: Mapped[str] = mapped_column(GUID, ForeignKey("patients.id"), nullable=False)
    telecaller_id: Mapped[str] = mapped_column(GUID, ForeignKey("users.id"), nullable=False)
    assigned_by: Mapped[str] = mapped_column(GUID, ForeignKey("users.id"), nullable=False)
    call_date: Mapped[Date] = mapped_column(Date, nullable=False)
    priority: Mapped[int] = mapped_column(SmallInteger, default=0)
    status: Mapped[str] = mapped_column(String(15), nullable=False, default="pending")
    rescheduled_to: Mapped[Optional[Date]] = mapped_column(Date)


class Call(Base, TimestampMixin):
    __tablename__ = "calls"
    __table_args__ = (
        # Every report window is "this telecaller, called_at between X and Y".
        Index("ix_call_tc_called_at", "telecaller_id", "called_at"),
        Index("ix_call_clinic_called_at", "clinic_id", "called_at"),
    )
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    clinic_id: Mapped[str] = mapped_column(GUID, ForeignKey("clinics.id"), nullable=False)
    assignment_id: Mapped[str] = mapped_column(GUID, ForeignKey("call_assignments.id"), nullable=False)
    patient_id: Mapped[str] = mapped_column(GUID, ForeignKey("patients.id"), nullable=False)
    telecaller_id: Mapped[str] = mapped_column(GUID, ForeignKey("users.id"), nullable=False)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)
    onboarding_decision: Mapped[Optional[str]] = mapped_column(String(15))
    decision_note: Mapped[Optional[str]] = mapped_column(Text)
    disease_id: Mapped[Optional[str]] = mapped_column(GUID, ForeignKey("diseases.id"))
    # The moment the phone call happened, which the telecaller may log later in
    # the day — report/metric windows key off this, never off created_at.
    called_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    recording_path: Mapped[Optional[str]] = mapped_column(Text)
    recording_mime: Mapped[Optional[str]] = mapped_column(String(80))
    recording_duration_s: Mapped[Optional[int]] = mapped_column(Integer)
    processing_status: Mapped[str] = mapped_column(String(15), nullable=False, default="none")
    error_message: Mapped[Optional[str]] = mapped_column(Text)

    @property
    def has_recording(self) -> bool:
        """Serialised in place of recording_path so the API never exposes a
        server filesystem path to the client."""
        return bool(self.recording_path)


class CallAnalysis(Base, TimestampMixin):
    __tablename__ = "call_analyses"
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    call_id: Mapped[str] = mapped_column(GUID, ForeignKey("calls.id"), nullable=False, unique=True)
    transcript: Mapped[str] = mapped_column(Text, nullable=False)
    segments: Mapped[Optional[list]] = mapped_column(JSON)
    scores: Mapped[Optional[dict]] = mapped_column(JSON)
    good_moments: Mapped[Optional[list]] = mapped_column(JSON)
    game_changer_lines: Mapped[Optional[list]] = mapped_column(JSON)
    mistakes: Mapped[Optional[list]] = mapped_column(JSON)
    missed_opportunities: Mapped[Optional[list]] = mapped_column(JSON)
    conversion_prediction: Mapped[Optional[str]] = mapped_column(String(10))
    conversion_reason: Mapped[Optional[str]] = mapped_column(Text)
    ai_model: Mapped[Optional[str]] = mapped_column(String(60))


class CaseStatusHistory(Base):
    __tablename__ = "case_status_history"
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    case_id: Mapped[str] = mapped_column(GUID, ForeignKey("cases.id"), nullable=False, index=True)
    from_status: Mapped[Optional[str]] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    changed_by: Mapped[str] = mapped_column(GUID, ForeignKey("users.id"), nullable=False)
    comment: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class AuditLog(Base):
    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_clinic_created", "clinic_id", "created_at"),
        Index("ix_audit_entity", "entity_type", "entity_id"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    clinic_id: Mapped[Optional[str]] = mapped_column(GUID, ForeignKey("clinics.id"))
    user_id: Mapped[Optional[str]] = mapped_column(GUID, ForeignKey("users.id"))
    entity_type: Mapped[str] = mapped_column(String(30))
    entity_id: Mapped[Optional[str]] = mapped_column(GUID)
    action: Mapped[str] = mapped_column(String(20))
    diff: Mapped[Optional[dict]] = mapped_column(JSON)
    ip: Mapped[Optional[str]] = mapped_column(String(45))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class Remedy(Base, TimestampMixin):
    __tablename__ = "remedies"
    # Unique per owner, not globally: the system list (clinic_id NULL) and each
    # clinic's custom additions must be able to carry the same remedy name.
    __table_args__ = (UniqueConstraint("clinic_id", "name", name="uq_remedy_clinic_name"),)
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    abbreviation: Mapped[Optional[str]] = mapped_column(String(30))
    common_potencies: Mapped[Optional[list]] = mapped_column(JSON)
    keynotes: Mapped[Optional[str]] = mapped_column(Text)
    is_custom: Mapped[bool] = mapped_column(Boolean, default=False)
    clinic_id: Mapped[Optional[str]] = mapped_column(GUID, ForeignKey("clinics.id"))


class AiPromptTemplate(Base, TimestampMixin):
    __tablename__ = "ai_prompt_templates"
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    clinic_id: Mapped[Optional[str]] = mapped_column(GUID, ForeignKey("clinics.id"))
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    prompt_type: Mapped[str] = mapped_column(String(20), nullable=False, default="analysis")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    section_toggles: Mapped[Optional[dict]] = mapped_column(JSON)
    extra_instructions: Mapped[Optional[str]] = mapped_column(Text)
    version: Mapped[int] = mapped_column(SmallInteger, default=1)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[Optional[str]] = mapped_column(GUID, ForeignKey("users.id"))


class AiSetting(Base, TimestampMixin):
    __tablename__ = "ai_settings"
    clinic_id: Mapped[str] = mapped_column(GUID, ForeignKey("clinics.id"), primary_key=True)
    output_language: Mapped[str] = mapped_column(String(10), default="en")
    max_regenerations: Mapped[int] = mapped_column(SmallInteger, default=5)
    rag_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    rag_top_k: Mapped[int] = mapped_column(SmallInteger, default=10)
    model_tier: Mapped[str] = mapped_column(String(20), default="free")
    monthly_token_budget: Mapped[Optional[int]] = mapped_column(Integer)


class TelecallerReport(Base, TimestampMixin):
    __tablename__ = "telecaller_reports"
    __table_args__ = (
        UniqueConstraint("telecaller_id", "report_type", "period_start", name="uq_tc_report"),
    )
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    clinic_id: Mapped[str] = mapped_column(GUID, ForeignKey("clinics.id"), nullable=False)
    telecaller_id: Mapped[str] = mapped_column(GUID, ForeignKey("users.id"), nullable=False)
    report_type: Mapped[str] = mapped_column(String(10), nullable=False)  # daily / weekly
    period_start: Mapped[Date] = mapped_column(Date, nullable=False)
    period_end: Mapped[Date] = mapped_column(Date, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    metrics: Mapped[Optional[dict]] = mapped_column(JSON)
    call_references: Mapped[Optional[list]] = mapped_column(JSON)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class TelecallerMetricsDaily(Base):
    __tablename__ = "telecaller_metrics_daily"
    __table_args__ = (
        UniqueConstraint("telecaller_id", "metric_date", name="uq_tc_metrics"),
    )
    id: Mapped[str] = mapped_column(GUID, primary_key=True, default=gen_uuid)
    clinic_id: Mapped[str] = mapped_column(GUID, ForeignKey("clinics.id"), nullable=False)
    telecaller_id: Mapped[str] = mapped_column(GUID, ForeignKey("users.id"), nullable=False)
    metric_date: Mapped[Date] = mapped_column(Date, nullable=False)
    calls_assigned: Mapped[int] = mapped_column(Integer, default=0)
    calls_completed: Mapped[int] = mapped_column(Integer, default=0)
    calls_connected: Mapped[int] = mapped_column(Integer, default=0)
    conversions: Mapped[int] = mapped_column(Integer, default=0)
    conversion_rate: Mapped[Optional[float]] = mapped_column(default=0.0)
    avg_scores: Mapped[Optional[dict]] = mapped_column(JSON)
    repeated_mistake_count: Mapped[int] = mapped_column(Integer, default=0)

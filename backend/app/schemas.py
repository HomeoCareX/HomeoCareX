import re
from datetime import date, datetime
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Closed vocabularies. The DB columns are short VARCHARs, so an unchecked value
# is both bad data and a truncation error on PostgreSQL.
CallOutcome = Literal["connected", "no_answer", "busy", "wrong_number", "call_later"]
OnboardingDecision = Literal["yes", "no", "follow_up"]
PatientType = Literal["clinic", "online"]
PatientStatus = Literal["lead", "onboarded", "active", "not_interested"]
# Kept in step with models.LEAD_SOURCES / models.DROP_REASONS — a closed set is
# what makes "which camp actually converts" and "why are we losing leads"
# answerable with a GROUP BY instead of a text search.
LeadSourceChoice = Literal[
    "walk_in", "phone_enquiry", "referral", "camp", "online_ad", "social_media",
    "google", "existing_patient", "other",
]
DropReasonChoice = Literal[
    "cost", "distance", "spouse_family", "trying_allopathy", "not_interested",
    "unreachable", "went_elsewhere", "other",
]


# ---------- Auth / Registration ----------
class ClinicRegister(BaseModel):
    # clinic
    name: str
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = None
    phone: str
    email: Optional[str] = None
    registration_no: Optional[str] = None
    case_prefix: str = Field(default="CLN", max_length=10)
    # main doctor
    doctor_name: str
    doctor_phone: str
    doctor_email: Optional[str] = None
    qualification: Optional[str] = None
    council_reg_no: Optional[str] = None
    specialization: Optional[str] = None


class OtpSend(BaseModel):
    phone: str
    purpose: str = "login"  # register / login / reset / invite


class OtpVerify(BaseModel):
    phone: str
    code: str
    purpose: str = "login"


class PinSet(BaseModel):
    phone: str
    otp_token: str  # short-lived proof from otp/verify
    pin: str = Field(min_length=4, max_length=6)
    clinic_id: Optional[str] = None  # required when the phone exists in >1 clinic


class LoginRequest(BaseModel):
    phone: str
    pin: str
    clinic_id: Optional[str] = None  # §3.3 multi-clinic users pick a clinic


class ClinicChoice(BaseModel):
    """Returned as 409 detail when one phone belongs to several clinics."""
    clinic_id: str
    clinic_name: str
    role: str


class RefreshRequest(BaseModel):
    refresh_token: str


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: "UserOut"


# ---------- Users / Staff ----------
class StaffInvite(BaseModel):
    name: str
    phone: str
    email: Optional[str] = None
    role: str
    specialization: Optional[str] = None
    qualification: Optional[str] = None


class StaffAcceptInvite(BaseModel):
    phone: str
    invite_code: str
    otp_token: str
    pin: str = Field(min_length=4, max_length=6)
    clinic_id: Optional[str] = None  # disambiguates a phone invited by >1 clinic


class StaffUpdate(BaseModel):
    role: Optional[str] = None
    is_active: Optional[bool] = None
    specialization: Optional[str] = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    clinic_id: str
    name: str
    phone: str
    email: Optional[str] = None
    role: str
    role_level: int
    is_active: bool
    # An invited member who has not set a PIN yet is not the same thing as a
    # deactivated one: reactivating them still leaves them unable to log in.
    invite_pending: bool = False

    @model_validator(mode="before")
    @classmethod
    def _derive_invite_pending(cls, data):
        # Only when validating an ORM row — dicts pass through untouched.
        if hasattr(data, "pin_hash"):
            return {
                **{f: getattr(data, f) for f in cls.model_fields if hasattr(data, f)},
                "invite_pending": data.pin_hash is None,
            }
        return data


class StaffOption(BaseModel):
    """Just enough to render an assignment drop-down — no contact details."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    role: str
    is_active: bool


class MeOut(UserOut):
    qualification: Optional[str] = None
    council_reg_no: Optional[str] = None
    specialization: Optional[str] = None
    photo_url: Optional[str] = None
    signature_url: Optional[str] = None
    last_login_at: Optional[datetime] = None
    clinic_name: Optional[str] = None


class MeUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    qualification: Optional[str] = None
    council_reg_no: Optional[str] = None
    specialization: Optional[str] = None


class PinChange(BaseModel):
    current_pin: str
    new_pin: str = Field(min_length=4, max_length=6)


# ---------- Patients ----------
def _clean_phone(v: Optional[str]) -> Optional[str]:
    """Accept the shapes people actually type (+91, spaces, dashes) and store
    the bare national number. A phone identifies the patient and is the
    tap-to-dial target, so anything that isn't a real number is rejected."""
    if v is None:
        return None
    digits = re.sub(r"[\s\-()]", "", v.strip())
    if digits.startswith("+91"):
        digits = digits[3:]
    elif digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    if not re.fullmatch(r"[6-9]\d{9}", digits):
        raise ValueError("Enter a valid 10-digit Indian mobile number")
    return digits


class PatientCreate(BaseModel):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: Optional[str] = Field(default=None, max_length=100)
    gender: Optional[Literal["male", "female", "other"]] = None
    dob: Optional[date] = None
    age_years: Optional[int] = Field(default=None, ge=0, le=120)
    phone: str
    alt_phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    pincode: Optional[str] = None
    blood_group: Optional[str] = None
    allergies: Optional[str] = None
    chronic_conditions: Optional[str] = None
    current_medications: Optional[str] = None
    family_history: Optional[str] = None
    referred_by: Optional[str] = None
    assigned_doctor_id: Optional[str] = None
    assigned_telecaller_id: Optional[str] = None
    patient_type: PatientType = "clinic"
    abha_id: Optional[str] = None
    consent_recording: bool = False
    patient_status: PatientStatus = "active"  # active for walk-in; 'lead' for telecalling
    primary_disease_id: Optional[str] = None
    lead_source: Optional[LeadSourceChoice] = None
    lead_notes: Optional[str] = None

    _phone_ok = field_validator("phone", "alt_phone")(_clean_phone)

    @field_validator("dob")
    @classmethod
    def dob_not_future(cls, v):
        if v and v > date.today():
            raise ValueError("Date of birth cannot be in the future")
        return v


class PatientUpdate(BaseModel):
    first_name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    last_name: Optional[str] = Field(default=None, max_length=100)
    gender: Optional[Literal["male", "female", "other"]] = None
    dob: Optional[date] = None
    age_years: Optional[int] = Field(default=None, ge=0, le=120)
    phone: Optional[str] = None
    alt_phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    pincode: Optional[str] = None
    blood_group: Optional[str] = None
    allergies: Optional[str] = None
    chronic_conditions: Optional[str] = None
    current_medications: Optional[str] = None
    family_history: Optional[str] = None
    referred_by: Optional[str] = None
    assigned_doctor_id: Optional[str] = None
    assigned_telecaller_id: Optional[str] = None
    patient_type: Optional[PatientType] = None
    patient_status: Optional[PatientStatus] = None
    primary_disease_id: Optional[str] = None
    lead_source: Optional[LeadSourceChoice] = None
    lead_notes: Optional[str] = None
    drop_reason: Optional[DropReasonChoice] = None
    drop_reason_note: Optional[str] = None

    _phone_ok = field_validator("phone", "alt_phone")(_clean_phone)


class PatientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    clinic_id: str
    patient_code: str
    first_name: str
    last_name: Optional[str] = None
    gender: Optional[str] = None
    dob: Optional[date] = None
    age_years: Optional[int] = None
    phone: str
    alt_phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    pincode: Optional[str] = None
    blood_group: Optional[str] = None
    allergies: Optional[str] = None
    chronic_conditions: Optional[str] = None
    current_medications: Optional[str] = None
    family_history: Optional[str] = None
    referred_by: Optional[str] = None
    abha_id: Optional[str] = None
    assigned_doctor_id: Optional[str] = None
    assigned_telecaller_id: Optional[str] = None
    patient_type: Optional[str] = "clinic"
    patient_status: str
    primary_disease_id: Optional[str] = None
    lead_notes: Optional[str] = None
    lead_source: Optional[str] = None
    drop_reason: Optional[str] = None
    drop_reason_note: Optional[str] = None
    consent_recording: bool
    created_at: datetime

    @field_validator("patient_type", mode="before")
    @classmethod
    def default_patient_type(cls, v):
        return v or "clinic"


class DiseaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    name_gu: Optional[str] = None
    category: Optional[str] = None


# ---------- Cases ----------
class CaseCreate(BaseModel):
    case_type: str = "new"


class CaseMediaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    media_type: str
    mime_type: Optional[str] = None
    duration_seconds: Optional[int] = None


class TranscriptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    version: int
    language: str
    content: str
    segments: Optional[list] = None
    ai_model: Optional[str] = None


class AnalysisOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    version: int
    refinement_instruction: Optional[str] = None
    is_selected: bool = True
    feedback: Optional[int] = None
    clinical_analysis: Optional[str] = None
    remedy_suggestions: Optional[str] = None
    rubrics: Optional[list] = None
    miasm: Optional[str] = None
    ai_model: Optional[str] = None


class CaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    patient_id: str
    case_number: Optional[str] = None
    status: str
    taken_by: str
    reviewed_by: Optional[str] = None
    chief_complaint_summary: Optional[str] = None
    assistant_comment: Optional[str] = None
    doctor_feedback: Optional[str] = None
    error_message: Optional[str] = None
    submitted_at: Optional[datetime] = None
    finalized_at: Optional[datetime] = None
    created_at: datetime
    case_type: str = "new"
    parent_case_id: Optional[str] = None
    next_visit_date: Optional[date] = None
    pdf_url: Optional[str] = None
    outcome: Optional[str] = None
    outcome_note: Optional[str] = None
    outcome_recorded_at: Optional[datetime] = None


class PrescriptionItemIn(BaseModel):
    remedy_name: str
    potency: Optional[str] = None
    dose_form: Optional[str] = None
    quantity: Optional[str] = None
    frequency: Optional[str] = None
    duration: Optional[str] = None
    instructions: Optional[str] = None


class PrescriptionItemOut(PrescriptionItemIn):
    model_config = ConfigDict(from_attributes=True)
    id: str


class PrescriptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    status: str
    written_by: str
    approved_by: Optional[str] = None
    general_advice: Optional[str] = None
    items: list[PrescriptionItemOut] = []


class AssessmentUpdate(BaseModel):
    assistant_comment: Optional[str] = None
    general_advice: Optional[str] = None
    items: list[PrescriptionItemIn] = []
    # When the patient should come back. Drives the follow-up queue.
    next_visit_date: Optional[date] = None

    @field_validator("next_visit_date")
    @classmethod
    def not_in_the_past(cls, v):
        if v and v < date.today():
            raise ValueError("Next visit date cannot be in the past")
        return v


class ReturnCase(BaseModel):
    feedback: str


class PatientMiniOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    first_name: str
    last_name: Optional[str] = None
    patient_code: str
    age_years: Optional[int] = None
    gender: Optional[str] = None


class CaseDetailOut(CaseOut):
    media: list[CaseMediaOut] = []
    transcript: Optional[TranscriptOut] = None
    analysis: Optional[AnalysisOut] = None
    prescription: Optional[PrescriptionOut] = None
    patient: Optional[PatientMiniOut] = None
    ai_mock_mode: bool = False
    # Populated on follow-up cases so the doctor can see what was prescribed
    # last time without loading the parent case separately — this is the
    # information the second prescription actually turns on.
    parent: Optional["ParentCaseOut"] = None


class ParentCaseOut(BaseModel):
    """Just enough of the previous case to decide the next prescription."""

    model_config = ConfigDict(from_attributes=True)
    id: str
    case_number: Optional[str] = None
    finalized_at: Optional[datetime] = None
    next_visit_date: Optional[date] = None
    chief_complaint_summary: Optional[str] = None
    items: list[PrescriptionItemOut] = []
    general_advice: Optional[str] = None


# ---------- Follow-ups & outcomes ----------
OutcomeChoice = Literal[
    "better", "same", "worse", "aggravation_then_better", "not_assessed"
]


class FollowUpCreate(BaseModel):
    """Open a follow-up visit for a finalized case."""

    # Recorded against the PARENT case's prescription, not this new visit.
    outcome: Optional[OutcomeChoice] = None
    outcome_note: Optional[str] = None
    # Carry the parent's complaint summary into the new case (default on — the
    # follow-up is about the same complaint unless the doctor says otherwise).
    carry_forward_complaint: bool = True


class OutcomeUpdate(BaseModel):
    outcome: OutcomeChoice
    outcome_note: Optional[str] = None


class DueFollowUpOut(BaseModel):
    """A finalized case whose next visit is due and has no follow-up yet."""

    case_id: str
    case_number: Optional[str] = None
    patient_id: str
    patient_name: str
    patient_phone: str
    next_visit_date: date
    days_overdue: int
    chief_complaint_summary: Optional[str] = None
    last_remedy: Optional[str] = None


class RemedyOutcomeRow(BaseModel):
    remedy_name: str
    total: int
    better: int = 0
    same: int = 0
    worse: int = 0
    aggravation_then_better: int = 0
    not_assessed: int = 0
    # Share of assessed follow-ups that improved, 0-100. None when nothing has
    # been assessed yet — an unmeasured remedy must not read as 0% effective.
    improved_pct: Optional[float] = None


class FunnelOut(BaseModel):
    """Lead-to-retained funnel. second_visit_rate is the practice's real health metric."""

    leads: int = 0
    contacted: int = 0
    onboarded: int = 0
    first_visit: int = 0
    second_visit: int = 0
    retained: int = 0  # three or more finalized cases
    lead_to_onboard_rate: float = 0.0
    second_visit_rate: float = 0.0
    avg_cases_per_patient: float = 0.0


class LeadSourceRow(BaseModel):
    lead_source: str
    leads: int = 0
    onboarded: int = 0
    first_visit: int = 0
    conversion_rate: float = 0.0


class DropReasonRow(BaseModel):
    drop_reason: str
    count: int = 0


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    type: str
    message: str
    entity_type: Optional[str] = None
    entity_id: Optional[str] = None
    read_at: Optional[datetime] = None
    created_at: datetime


# ---------- Telecalling (Module B) ----------
# Leads are `patients` rows with patient_status='lead' — created via the existing
# POST /v1/patients (§3.9.1: "no duplication, same row for the patient's lifetime").
class LeadFieldsUpdate(BaseModel):
    address: Optional[str] = None
    primary_disease_id: Optional[str] = None
    lead_notes: Optional[str] = None


class CallAssignmentCreate(BaseModel):
    patient_ids: list[str]
    telecaller_id: str
    call_date: date


class SelfQueueCreate(BaseModel):
    patient_id: str
    call_date: date


class CallAssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    patient_id: str
    telecaller_id: str
    call_date: date
    status: str
    patient: Optional[PatientOut] = None


class CallCreate(BaseModel):
    # Either anchor the call to a list entry the telecaller was given, or name the
    # patient directly and let the API find/open an assignment for that date —
    # a call that actually happened must be loggable even with no list built.
    assignment_id: Optional[str] = None
    patient_id: Optional[str] = None
    outcome: CallOutcome
    onboarding_decision: Optional[OnboardingDecision] = None
    decision_note: Optional[str] = None
    disease_id: Optional[str] = None  # disease confirmed on this call
    reschedule_date: Optional[date] = None
    # Telecallers often log a batch of calls at the end of the shift, so the
    # moment of the call can be back-dated. Defaults to now; never in the future.
    called_at: Optional[datetime] = None

    @model_validator(mode="after")
    def _needs_a_target(self):
        if not self.assignment_id and not self.patient_id:
            raise ValueError("Provide either assignment_id or patient_id")
        return self


class CallAnalysisOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    transcript: str
    segments: Optional[list] = None
    scores: Optional[dict] = None
    good_moments: Optional[list] = None
    game_changer_lines: Optional[list] = None
    mistakes: Optional[list] = None
    missed_opportunities: Optional[list] = None
    conversion_prediction: Optional[str] = None
    conversion_reason: Optional[str] = None
    ai_model: Optional[str] = None


class CallOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    assignment_id: str
    patient_id: str
    outcome: str
    onboarding_decision: Optional[str] = None
    decision_note: Optional[str] = None
    processing_status: str
    error_message: Optional[str] = None
    created_at: datetime
    # When the call happened, which for a back-dated entry is not created_at —
    # the history list must show this or a batch logged at day's end reads wrong.
    called_at: datetime
    # Reads the model property, so the path itself never leaves the server.
    has_recording: bool = False
    recording_duration_s: Optional[int] = None


class CallDetailOut(CallOut):
    analysis: Optional[CallAnalysisOut] = None
    ai_mock_mode: bool = False


# ---------- Telecaller Reports & Metrics ----------
class TelecallerReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    telecaller_id: str
    report_type: str
    period_start: date
    period_end: date
    content: str
    metrics: Optional[dict] = None
    call_references: Optional[list] = None
    generated_at: datetime
    read_at: Optional[datetime] = None


class TelecallerMetricsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    metric_date: date
    calls_assigned: int = 0
    calls_completed: int = 0
    calls_connected: int = 0
    conversions: int = 0
    conversion_rate: Optional[float] = 0.0
    avg_scores: Optional[dict] = None
    repeated_mistake_count: int = 0


class TelecallerOverviewItem(BaseModel):
    telecaller_id: str
    name: str
    total_calls: int = 0
    total_connected: int = 0
    total_conversions: int = 0
    # conversion_rate is conversions/connected — total_connected must travel with
    # it, or the table reads as arithmetically wrong next to total_calls.
    conversion_rate: float = 0.0
    avg_scores: Optional[dict] = None
    trend: str = "stable"  # improving / declining / stable


# ---------- Remedies ----------
class RemedyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    abbreviation: Optional[str] = None
    common_potencies: Optional[list] = None
    keynotes: Optional[str] = None
    is_custom: bool = False


class RemedyCreate(BaseModel):
    """A clinic-specific addition to the master list."""

    name: str = Field(min_length=2, max_length=255)
    abbreviation: Optional[str] = Field(default=None, max_length=30)
    common_potencies: Optional[list[str]] = None
    keynotes: Optional[str] = None


# ---------- AI Settings ----------
class AiPromptTemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    prompt_type: str
    content: str
    section_toggles: Optional[dict] = None
    extra_instructions: Optional[str] = None
    version: int = 1
    is_default: bool = False
    is_active: bool = True


class AiPromptTemplateCreate(BaseModel):
    name: str
    prompt_type: str = "analysis"
    content: str
    section_toggles: Optional[dict] = None
    extra_instructions: Optional[str] = None
    is_default: bool = False


class AiPromptTemplateUpdate(BaseModel):
    name: Optional[str] = None
    content: Optional[str] = None
    section_toggles: Optional[dict] = None
    extra_instructions: Optional[str] = None
    is_default: Optional[bool] = None
    is_active: Optional[bool] = None


class AiSettingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    output_language: str = "en"
    max_regenerations: int = 5
    rag_enabled: bool = True
    rag_top_k: int = 10
    model_tier: str = "free"
    monthly_token_budget: Optional[int] = None


class AiSettingUpdate(BaseModel):
    output_language: Optional[str] = None
    max_regenerations: Optional[int] = None
    rag_enabled: Optional[bool] = None
    rag_top_k: Optional[int] = None
    model_tier: Optional[str] = None
    monthly_token_budget: Optional[int] = None


# ---------- Analysis Refinement ----------
class RefineRequest(BaseModel):
    instruction: str


class AnalysisFeedback(BaseModel):
    feedback: int  # 1 or -1
    reason: Optional[str] = None


# ---------- Case status history ----------
class CaseStatusHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    from_status: Optional[str] = None
    to_status: str
    changed_by: str
    comment: Optional[str] = None
    created_at: datetime


# ---------- Audit ----------
class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: Optional[str] = None
    entity_type: str
    entity_id: Optional[str] = None
    action: str
    diff: Optional[dict] = None
    created_at: datetime


# ---------- Clinic Settings ----------
class ClinicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = None
    phone: str
    email: Optional[str] = None
    registration_no: Optional[str] = None
    logo_url: Optional[str] = None
    case_prefix: str
    timings: Optional[dict] = None
    subscription_plan: str = "free"


class ClinicUpdate(BaseModel):
    name: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    registration_no: Optional[str] = None
    timings: Optional[dict] = None


# ---------- Transcript editing ----------
class TranscriptEdit(BaseModel):
    content: str


TokenPair.model_rebuild()
# CaseDetailOut references ParentCaseOut before it is defined.
CaseDetailOut.model_rebuild()

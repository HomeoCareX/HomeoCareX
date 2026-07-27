"""Per-clinic AI settings and prompt templates.

Both tables were modelled and given Pydantic schemas but never got endpoints,
so `analyses.prompt_template_id` has always been NULL and
`ai_settings.monthly_token_budget` was unenforceable. These endpoints make the
rows reachable; the analysis pipeline reads them via `active_template()` and
`settings_for()`.

Everything is gated on `settings.manage` (main doctor only by default) except
the read of the clinic's own AI settings, which any signed-in user needs to
know what output language to expect.
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import CREATE, UPDATE, diff_of, record, snapshot
from ..database import get_db
from ..deps import get_current_user, require
from ..models import AiPromptTemplate, AiSetting, Clinic, User
from ..schemas import (
    AiPromptTemplateCreate, AiPromptTemplateOut, AiPromptTemplateUpdate,
    AiSettingOut, AiSettingUpdate, ClinicOut, ClinicUpdate,
)

router = APIRouter(prefix="/v1/ai", tags=["ai-settings"])

clinic_router = APIRouter(prefix="/v1", tags=["clinic"])

SETTING_FIELDS = (
    "output_language", "max_regenerations", "rag_enabled", "rag_top_k",
    "model_tier", "monthly_token_budget",
)
TEMPLATE_FIELDS = (
    "name", "content", "section_toggles", "extra_instructions", "is_default",
    "is_active",
)


def settings_for(db: Session, clinic_id: str) -> AiSetting:
    """The clinic's AI settings row, created with defaults on first access."""
    row = db.get(AiSetting, clinic_id)
    if row is None:
        row = AiSetting(clinic_id=clinic_id)
        db.add(row)
        db.flush()
    return row


def active_template(db: Session, clinic_id: str, prompt_type: str = "analysis"):
    """The template the pipeline should use, or None to fall back to the built-in."""
    return db.scalar(
        select(AiPromptTemplate)
        .where(
            AiPromptTemplate.clinic_id == clinic_id,
            AiPromptTemplate.prompt_type == prompt_type,
            AiPromptTemplate.is_active.is_(True),
            AiPromptTemplate.is_default.is_(True),
        )
        .order_by(AiPromptTemplate.version.desc())
    )


@router.get("/settings", response_model=AiSettingOut)
def get_ai_settings(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    row = settings_for(db, user.clinic_id)
    db.commit()
    return row


@router.put("/settings", response_model=AiSettingOut)
def update_ai_settings(
    payload: AiSettingUpdate,
    user: User = Depends(require("settings.manage")),
    db: Session = Depends(get_db),
):
    row = settings_for(db, user.clinic_id)
    before = snapshot(row, SETTING_FIELDS)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    changes = diff_of(before, snapshot(row, SETTING_FIELDS))
    if changes:
        record(db, user, "ai_settings", user.clinic_id, UPDATE, diff=changes)
    db.commit()
    db.refresh(row)
    return row


@router.get("/prompt-templates", response_model=list[AiPromptTemplateOut])
def list_templates(
    prompt_type: Optional[str] = None,
    include_inactive: bool = False,
    user: User = Depends(require("settings.manage")),
    db: Session = Depends(get_db),
):
    stmt = select(AiPromptTemplate).where(AiPromptTemplate.clinic_id == user.clinic_id)
    if prompt_type:
        stmt = stmt.where(AiPromptTemplate.prompt_type == prompt_type)
    if not include_inactive:
        stmt = stmt.where(AiPromptTemplate.is_active.is_(True))
    return db.scalars(stmt.order_by(AiPromptTemplate.created_at.desc())).all()


def _clear_other_defaults(db: Session, clinic_id: str, prompt_type: str, keep_id: Optional[str]):
    """Only one default per prompt type — a second one makes the pipeline's choice arbitrary."""
    others = db.scalars(
        select(AiPromptTemplate).where(
            AiPromptTemplate.clinic_id == clinic_id,
            AiPromptTemplate.prompt_type == prompt_type,
            AiPromptTemplate.is_default.is_(True),
        )
    ).all()
    for other in others:
        if other.id != keep_id:
            other.is_default = False


@router.post("/prompt-templates", response_model=AiPromptTemplateOut, status_code=201)
def create_template(
    payload: AiPromptTemplateCreate,
    user: User = Depends(require("settings.manage")),
    db: Session = Depends(get_db),
):
    template = AiPromptTemplate(
        clinic_id=user.clinic_id,
        created_by=user.id,
        **payload.model_dump(),
    )
    db.add(template)
    db.flush()
    if template.is_default:
        _clear_other_defaults(db, user.clinic_id, template.prompt_type, template.id)
    record(db, user, "ai_prompt_template", template.id, CREATE,
           diff={"name": [None, template.name]})
    db.commit()
    db.refresh(template)
    return template


@router.patch("/prompt-templates/{template_id}", response_model=AiPromptTemplateOut)
def update_template(
    template_id: str,
    payload: AiPromptTemplateUpdate,
    user: User = Depends(require("settings.manage")),
    db: Session = Depends(get_db),
):
    template = db.get(AiPromptTemplate, template_id)
    if not template or template.clinic_id != user.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Template not found")

    before = snapshot(template, TEMPLATE_FIELDS)
    changes_requested = payload.model_dump(exclude_unset=True)
    for field, value in changes_requested.items():
        setattr(template, field, value)
    # Editing the prompt text is a new version — analyses already reference the
    # old one by id, so the audit trail needs the bump to stay meaningful.
    if "content" in changes_requested:
        template.version = (template.version or 1) + 1
    if template.is_default:
        _clear_other_defaults(db, user.clinic_id, template.prompt_type, template.id)

    changes = diff_of(before, snapshot(template, TEMPLATE_FIELDS))
    if changes:
        record(db, user, "ai_prompt_template", template.id, UPDATE, diff=changes)
    db.commit()
    db.refresh(template)
    return template


# ---------- Clinic profile ----------
@clinic_router.get("/clinic", response_model=ClinicOut)
def get_clinic(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.get(Clinic, user.clinic_id)


@clinic_router.put("/clinic", response_model=ClinicOut)
def update_clinic(
    payload: ClinicUpdate,
    user: User = Depends(require("clinic.edit")),
    db: Session = Depends(get_db),
):
    clinic = db.get(Clinic, user.clinic_id)
    before = snapshot(clinic, ("name", "phone", "email", "address", "city", "state", "pincode", "registration_no"))
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(clinic, k, v)
    changes = diff_of(before, snapshot(clinic, ("name", "phone", "email", "address", "city", "state", "pincode", "registration_no")))
    if changes:
        record(db, user, "clinic", clinic.id, UPDATE, diff=changes)
    db.commit()
    db.refresh(clinic)
    return clinic

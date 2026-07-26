"""Case state transitions — the single place a case's status may change.

`case_status_history` is required by spec (§3.5: every state change is
recorded) and had zero writers. Rather than trusting each call site to
remember, every transition goes through `set_status()`, which mutates the case
and stages the history row together. Assigning `case.status = ...` directly
anywhere else is a bug.

Nothing here commits — the caller owns the transaction, so the status, the
history row and whatever else the request changed land atomically.
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session

from .models import Case, CaseStatusHistory, User

# Transitions the application is allowed to make. Keyed by current status.
# `failed` is assessable and re-recordable on purpose: when transcription keeps
# failing the clinician must still be able to write the case up by hand.
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"processing", "cancelled"},
    "processing": {"ai_ready", "failed"},
    "ai_ready": {"in_assessment", "processing", "cancelled"},
    "failed": {"processing", "in_assessment", "cancelled"},
    "in_assessment": {"submitted", "processing", "cancelled"},
    "submitted": {"finalized", "returned"},
    "returned": {"submitted", "in_assessment", "processing", "cancelled"},
    "finalized": set(),
    "cancelled": set(),
}

# The background worker changes status with no user attached; history rows
# still need an actor, so they record the case's owner.
SYSTEM_ACTIONS = {"processing", "ai_ready", "failed"}


def can_transition(from_status: str, to_status: str) -> bool:
    return to_status in ALLOWED_TRANSITIONS.get(from_status, set())


def set_status(
    db: Session,
    case: Case,
    to_status: str,
    *,
    actor: Optional[User] = None,
    actor_id: Optional[str] = None,
    comment: Optional[str] = None,
) -> CaseStatusHistory:
    """Move `case` to `to_status` and stage the history row. Does not commit.

    A no-op re-entry into the same status is still recorded — "resubmitted
    after a return" is exactly the kind of thing the history exists to show.
    """
    changed_by = actor.id if actor is not None else actor_id or case.taken_by
    from_status = case.status
    case.status = to_status
    row = CaseStatusHistory(
        case_id=case.id,
        from_status=from_status,
        to_status=to_status,
        changed_by=changed_by,
        comment=comment,
    )
    db.add(row)
    return row

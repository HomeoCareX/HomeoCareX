"""Audit trail viewer (NFR §8) — read-only, clinic-scoped, `audit.view` only.

There is deliberately no write, update or delete endpoint: an audit log an
administrator can edit is not an audit log. Rows are written by `app.audit`
inside the same transaction as the change they describe.
"""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require
from ..models import AuditLog, User
from ..schemas import AuditLogOut

router = APIRouter(prefix="/v1", tags=["audit"])


@router.get("/audit", response_model=list[AuditLogOut])
def list_audit(
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    user_id: Optional[str] = None,
    action: Optional[str] = None,
    since: Optional[datetime] = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(require("audit.view")),
    db: Session = Depends(get_db),
):
    """Most recent first. Always filtered to the caller's own clinic."""
    stmt = select(AuditLog).where(AuditLog.clinic_id == user.clinic_id)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if since:
        stmt = stmt.where(AuditLog.created_at >= since)
    stmt = stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    return db.scalars(stmt.offset(offset).limit(limit)).all()

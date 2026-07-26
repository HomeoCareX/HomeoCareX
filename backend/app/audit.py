"""Audit trail for clinical reads and writes (NFR §8, DPDP 2023).

Every access to patient-identifiable clinical data must leave a record of who
touched what and when. The `audit_log` table existed from day one but nothing
wrote to it; this module is the single writer.

Design notes:

* `record()` only stages the row — it never commits. The caller's own commit
  flushes the audit row inside the same transaction as the change it describes,
  so an audit entry can never survive a rolled-back write (or vice versa).
* `record_read()` is the exception: reads have no surrounding write
  transaction, so it commits its own row and swallows failures. An audit write
  must never be the reason a doctor cannot open a case.
* Diffs store only changed fields, and `REDACTED_FIELDS` never make it in — the
  audit log is itself personal data and must not become a second copy of the
  record (or a plaintext store of PIN hashes).
"""
from __future__ import annotations

import logging
from typing import Any, Iterable, Optional

from fastapi import Request
from sqlalchemy.orm import Session

from .models import AuditLog, User

log = logging.getLogger(__name__)

# Never copied into a diff, even if they change.
REDACTED_FIELDS = {"pin_hash", "token_hash", "code_hash", "password"}

READ = "read"
CREATE = "create"
UPDATE = "update"
DELETE = "delete"


def client_ip(request: Optional[Request]) -> Optional[str]:
    """Best-effort caller IP, honouring one proxy hop."""
    if request is None:
        return None
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:45]
    return request.client.host[:45] if request.client else None


def diff_of(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """{field: [old, new]} for changed, non-redacted fields only."""
    out: dict[str, Any] = {}
    for key in set(before) | set(after):
        if key in REDACTED_FIELDS:
            continue
        old, new = before.get(key), after.get(key)
        if old != new:
            out[key] = [_jsonable(old), _jsonable(new)]
    return out


def snapshot(obj: Any, fields: Iterable[str]) -> dict[str, Any]:
    """Capture named attributes of a model instance for a later diff."""
    return {f: getattr(obj, f, None) for f in fields if f not in REDACTED_FIELDS}


def _jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def record(
    db: Session,
    user: Optional[User],
    entity_type: str,
    entity_id: Optional[str],
    action: str,
    *,
    diff: Optional[dict] = None,
    request: Optional[Request] = None,
    clinic_id: Optional[str] = None,
) -> AuditLog:
    """Stage an audit row. The caller must commit."""
    row = AuditLog(
        clinic_id=clinic_id or (user.clinic_id if user else None),
        user_id=user.id if user else None,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        diff=diff or None,
        ip=client_ip(request),
    )
    db.add(row)
    return row


def record_read(
    db: Session,
    user: Optional[User],
    entity_type: str,
    entity_id: Optional[str],
    *,
    request: Optional[Request] = None,
) -> None:
    """Log a clinical read and commit it immediately.

    Read endpoints have no write transaction to piggyback on. Failures are
    logged and swallowed: a broken audit table must not take down patient
    lookups mid-consultation.
    """
    try:
        record(db, user, entity_type, entity_id, READ, request=request)
        db.commit()
    except Exception:  # pragma: no cover - defensive
        db.rollback()
        log.exception("audit read log failed for %s/%s", entity_type, entity_id)

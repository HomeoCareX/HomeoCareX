"""Grant telecallers `patient.add` in clinics created before it was a default.

`backfill_permissions` only inserts rows that are missing — it never flips an
existing `allowed=False`, so clinics seeded before this permission moved into the
telecaller defaults would keep denying it forever. Idempotent: re-running it
changes nothing once every row is already True.

    docker exec homeoclinic-backend python -m scripts.grant_telecaller_patient_add
"""
from __future__ import annotations

import sys

from sqlalchemy import select

from app.database import SessionLocal
from app.models import RolePermission

ROLE = "telecaller"
PERMISSION = "patient.add"


def main() -> int:
    db = SessionLocal()
    try:
        rows = db.scalars(
            select(RolePermission).where(
                RolePermission.role == ROLE,
                RolePermission.permission == PERMISSION,
            )
        ).all()
        flipped = 0
        for r in rows:
            if not r.allowed:
                r.allowed = True
                flipped += 1
        if flipped:
            db.commit()
        print(f"{ROLE}.{PERMISSION}: {flipped} row(s) granted, {len(rows) - flipped} already allowed")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())

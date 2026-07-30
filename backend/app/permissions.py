"""Role/permission defaults derived from the §2 permission matrix.

Stored per-clinic in `role_permissions` (seeded at clinic creation) so the main
doctor can adjust them from a settings screen — not hard-coded at the call site.
"""

ROLES = {
    "main_doctor": 1,
    "senior_doctor": 2,
    "assistant_doctor": 3,
    "telecaller": 4,
    "receptionist": 5,
}

# Assignable roles when adding staff (main doctor is created at registration).
ASSIGNABLE_ROLES = ["senior_doctor", "assistant_doctor", "telecaller", "receptionist"]

# Canonical permission keys.
PERMS = [
    "clinic.edit",
    "staff.manage",
    "patient.add",
    "patient.edit",
    "patient.delete",
    "patient.view_all",
    "call_list.create",
    "call.upload",
    "telecall.view_all",
    "case.record",
    "case.assess",
    "case.approve",
    "case.finalize_edit",
    "knowledge.manage",
    "audit.view",
    "billing.manage",
    "settings.manage",
]

# role -> set of permission keys allowed by default.
DEFAULT_MATRIX: dict[str, set[str]] = {
    "main_doctor": set(PERMS),
    "senior_doctor": {
        "patient.add", "patient.edit", "patient.view_all", "call_list.create",
        "telecall.view_all", "case.record", "case.assess", "case.approve",
        "knowledge.manage",
    },
    "assistant_doctor": {
        "patient.add", "patient.edit", "case.record", "case.assess",
    },
    "telecaller": {
        # A telecaller takes enquiries directly, so they must be able to create
        # the lead and queue their own follow-up rather than wait for a list.
        "patient.add",
        "call.upload",
    },
    "receptionist": {
        "patient.add", "patient.edit", "patient.view_all", "call_list.create",
        "billing.manage",
    },
}


def default_permissions_rows(clinic_id: str):
    """Yield (role, permission, allowed) tuples to seed a new clinic."""
    for role in ROLES:
        allowed = DEFAULT_MATRIX.get(role, set())
        for perm in PERMS:
            yield role, perm, perm in allowed


def backfill_permissions(db) -> int:
    """Insert rows for permission keys added after a clinic was created.

    Existing clinics would otherwise silently deny every new permission (the
    lookup in deps.has_permission treats a missing row as "not allowed"), so a
    code deploy that adds a PERMS entry must seed it for every clinic. Only
    inserts missing rows — never overwrites an admin's customisation.
    """
    from sqlalchemy import select

    from .models import Clinic, RolePermission

    existing = {
        (r.clinic_id, r.role, r.permission)
        for r in db.scalars(select(RolePermission)).all()
    }
    added = 0
    for clinic in db.scalars(select(Clinic)).all():
        for role, perm, allowed in default_permissions_rows(clinic.id):
            if (clinic.id, role, perm) in existing:
                continue
            db.add(RolePermission(
                clinic_id=clinic.id, role=role, permission=perm, allowed=allowed
            ))
            added += 1
    if added:
        db.commit()
    return added

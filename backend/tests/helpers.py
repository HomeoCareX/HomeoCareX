"""Shared bootstrap helpers for the end-to-end tests."""
from __future__ import annotations


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def otp_proof(client, phone: str, purpose: str) -> str:
    code = client.post(
        "/v1/auth/otp/send", json={"phone": phone, "purpose": purpose}
    ).json()["dev_code"]
    return client.post(
        "/v1/auth/otp/verify", json={"phone": phone, "code": code, "purpose": purpose}
    ).json()["otp_token"]


def register_clinic(client, *, name: str, prefix: str, doctor: str, doctor_phone: str,
                    pin: str = "1234") -> dict:
    """Create a clinic + its main doctor and return ids plus an auth header."""
    reg = client.post("/v1/auth/register-clinic", json={
        "name": name, "phone": f"079{prefix}0000"[:11], "case_prefix": prefix,
        "doctor_name": doctor, "doctor_phone": doctor_phone, "qualification": "BHMS",
    })
    assert reg.status_code == 201, reg.text
    proof = otp_proof(client, doctor_phone, "register")
    tok = client.post("/v1/auth/pin/set", json={
        "phone": doctor_phone, "otp_token": proof, "pin": pin,
        "clinic_id": reg.json()["clinic_id"],
    })
    assert tok.status_code == 200, tok.text
    return {
        "clinic_id": reg.json()["clinic_id"],
        "doctor_id": reg.json()["doctor_id"],
        "phone": doctor_phone,
        "pin": pin,
        "h": auth(tok.json()["access_token"]),
    }


def add_staff(client, admin_h, *, name: str, phone: str, role: str, pin: str,
              clinic_id: str | None = None) -> dict:
    """Invite a staff member, accept the invite, log in, return id + header."""
    inv = client.post("/v1/staff/invite", headers=admin_h,
                      json={"name": name, "phone": phone, "role": role})
    assert inv.status_code == 201, inv.text
    proof = otp_proof(client, phone, "invite")
    body = {"phone": phone, "invite_code": inv.json()["dev_invite_code"],
            "otp_token": proof, "pin": pin}
    if clinic_id:
        body["clinic_id"] = clinic_id
    acc = client.post("/v1/staff/accept-invite", json=body)
    assert acc.status_code == 200, acc.text

    login_body = {"phone": phone, "pin": pin}
    if clinic_id:
        login_body["clinic_id"] = clinic_id
    tok = client.post("/v1/auth/login", json=login_body)
    assert tok.status_code == 200, tok.text
    return {"id": inv.json()["staff_id"], "phone": phone, "pin": pin,
            "h": auth(tok.json()["access_token"])}

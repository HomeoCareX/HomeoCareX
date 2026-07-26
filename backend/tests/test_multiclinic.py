"""Two clinics on one deployment must never see each other's data (§8 Scalability).

Both clinics deliberately reuse the same staff phone numbers and the same
patient phone numbers — phone is only unique *per clinic* (§5.2), so this is
the case that breaks a naive global lookup.
"""
from helpers import add_staff, register_clinic

SHARED_DOCTOR_PHONE = "9825000001"
SHARED_TELECALLER_PHONE = "9811000001"
SHARED_PATIENT_PHONE = "9898000001"


def _two_clinics(client):
    a = register_clinic(client, name="Shanti Homeo", prefix="SHC",
                        doctor="Dr Meera", doctor_phone="9825011111", pin="1111")
    b = register_clinic(client, name="Aarogya Homeo", prefix="AHC",
                        doctor="Dr Kunal", doctor_phone="9825022222", pin="2222")
    return a, b


def test_same_phone_in_two_clinics_must_pick_one(client):
    a = register_clinic(client, name="Shanti Homeo", prefix="SHC",
                        doctor="Dr Meera", doctor_phone=SHARED_DOCTOR_PHONE, pin="1111")
    b = register_clinic(client, name="Aarogya Homeo", prefix="AHC",
                        doctor="Dr Meera", doctor_phone=SHARED_DOCTOR_PHONE, pin="2222")
    assert a["clinic_id"] != b["clinic_id"]

    # Ambiguous login is refused rather than silently resolved to a clinic.
    ambiguous = client.post("/v1/auth/login",
                            json={"phone": SHARED_DOCTOR_PHONE, "pin": "1111"})
    assert ambiguous.status_code == 409
    names = {c["clinic_name"] for c in ambiguous.json()["detail"]["clinics"]}
    assert names == {"Shanti Homeo", "Aarogya Homeo"}

    # The picker endpoint offers the same choice to the login screen.
    choices = client.post("/v1/auth/clinics-for-phone",
                          json={"phone": SHARED_DOCTOR_PHONE}).json()["clinics"]
    assert len(choices) == 2

    # With a clinic chosen, each PIN only opens its own clinic's account.
    ok = client.post("/v1/auth/login", json={
        "phone": SHARED_DOCTOR_PHONE, "pin": "1111", "clinic_id": a["clinic_id"]})
    assert ok.status_code == 200
    assert ok.json()["user"]["clinic_id"] == a["clinic_id"]
    wrong_pin = client.post("/v1/auth/login", json={
        "phone": SHARED_DOCTOR_PHONE, "pin": "1111", "clinic_id": b["clinic_id"]})
    assert wrong_pin.status_code == 401


def test_patients_and_staff_are_clinic_scoped(client):
    a, b = _two_clinics(client)

    # Both clinics register a patient on the same phone number.
    pa = client.post("/v1/patients", headers=a["h"], json={
        "first_name": "Ramesh", "phone": SHARED_PATIENT_PHONE, "age_years": 42,
        "patient_type": "clinic"})
    pb = client.post("/v1/patients", headers=b["h"], json={
        "first_name": "Ramesh", "phone": SHARED_PATIENT_PHONE, "age_years": 42,
        "patient_type": "clinic"})
    assert pa.status_code == 201 and pb.status_code == 201
    assert pa.json()["patient_code"] == "SHC-P-000001"
    assert pb.json()["patient_code"] == "AHC-P-000001"

    # Each doctor's list contains only their own clinic's row...
    assert [p["id"] for p in client.get("/v1/patients", headers=a["h"]).json()] == [pa.json()["id"]]
    assert [p["id"] for p in client.get("/v1/patients", headers=b["h"]).json()] == [pb.json()["id"]]
    # ...and a direct fetch across the boundary is a 404, not a leak.
    assert client.get(f"/v1/patients/{pb.json()['id']}", headers=a["h"]).status_code == 404
    assert client.get(f"/v1/patients/{pa.json()['id']}", headers=b["h"]).status_code == 404

    # Staff lists don't bleed either, even with the same phone in both clinics.
    add_staff(client, a["h"], name="Nina A", phone=SHARED_TELECALLER_PHONE,
              role="telecaller", pin="3333", clinic_id=a["clinic_id"])
    add_staff(client, b["h"], name="Nina B", phone=SHARED_TELECALLER_PHONE,
              role="telecaller", pin="4444", clinic_id=b["clinic_id"])
    assert {s["name"] for s in client.get("/v1/staff", headers=a["h"]).json()} == {
        "Dr Meera", "Nina A"}
    assert {s["name"] for s in client.get("/v1/staff", headers=b["h"]).json()} == {
        "Dr Kunal", "Nina B"}


def test_call_assignment_cannot_cross_clinics(client):
    a, b = _two_clinics(client)
    tc_a = add_staff(client, a["h"], name="Nina A", phone="9811100001",
                     role="telecaller", pin="3333")
    lead_b = client.post("/v1/patients", headers=b["h"], json={
        "first_name": "Other Clinic Lead", "phone": "9700000002", "age_years": 30,
        "patient_type": "online"}).json()

    # Clinic A's receptionist cannot assign clinic B's lead: the patient is
    # skipped rather than assigned across the tenant boundary.
    res = client.post("/v1/call-assignments", headers=a["h"], json={
        "patient_ids": [lead_b["id"]], "telecaller_id": tc_a["id"],
        "call_date": "2026-07-27"})
    assert res.status_code == 201
    assert res.json() == {"created": 0, "skipped_duplicates": 0}
    assert client.get("/v1/my/calls?call_date=2026-07-27", headers=tc_a["h"]).json() == []

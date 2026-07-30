"""End-to-end smoke test for the auth + patients + staff slice.

Run: cd backend && . .venv/bin/activate && python -m pytest -q
(uses a temporary SQLite DB)
"""
"""The `client` fixture lives in conftest.py (env set before app import)."""


def _bootstrap_main_doctor(c):
    c.post("/v1/auth/register-clinic", json={
        "name": "Shanti Homeo Clinic", "phone": "07940001111", "case_prefix": "SHC",
        "doctor_name": "Dr Meera", "doctor_phone": "9825011111", "qualification": "BHMS"})
    code = c.post("/v1/auth/otp/send", json={"phone": "9825011111", "purpose": "register"}).json()["dev_code"]
    proof = c.post("/v1/auth/otp/verify", json={"phone": "9825011111", "code": code, "purpose": "register"}).json()["otp_token"]
    tok = c.post("/v1/auth/pin/set", json={"phone": "9825011111", "otp_token": proof, "pin": "1234"})
    return {"Authorization": f"Bearer {tok.json()['access_token']}"}


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_full_flow(client):
    H = _bootstrap_main_doctor(client)

    assert client.post("/v1/auth/login", json={"phone": "9825011111", "pin": "1234"}).status_code == 200
    assert client.post("/v1/auth/login", json={"phone": "9825011111", "pin": "0000"}).status_code == 401
    assert len(client.get("/v1/diseases", headers=H).json()) >= 10

    p = client.post("/v1/patients", headers=H, json={
        "first_name": "Ramesh", "last_name": "Patel", "phone": "9898989898",
        "age_years": 42, "gender": "male", "patient_status": "active"})
    assert p.status_code == 201
    assert p.json()["patient_code"] == "SHC-P-000001"
    assert client.post("/v1/patients", headers=H, json={
        "first_name": "Dup", "phone": "9898989898", "age_years": 1}).status_code == 409
    assert len(client.get("/v1/patients?q=Ramesh", headers=H).json()) == 1


def test_staff_invite_and_permissions(client):
    H = _bootstrap_main_doctor(client)
    inv = client.post("/v1/staff/invite", headers=H, json={
        "name": "Nina", "phone": "9811122233", "role": "telecaller"})
    assert inv.status_code == 201
    icode = inv.json()["dev_invite_code"]
    iotp = client.post("/v1/auth/otp/send", json={"phone": "9811122233", "purpose": "invite"}).json()["dev_code"]
    iproof = client.post("/v1/auth/otp/verify", json={"phone": "9811122233", "code": iotp, "purpose": "invite"}).json()["otp_token"]
    acc = client.post("/v1/staff/accept-invite", json={
        "phone": "9811122233", "invite_code": icode, "otp_token": iproof, "pin": "4321"})
    assert acc.status_code == 200

    tlog = client.post("/v1/auth/login", json={"phone": "9811122233", "pin": "4321"}).json()["access_token"]
    TH = {"Authorization": f"Bearer {tlog}"}

    # A telecaller takes enquiries on the phone, so creating the lead is allowed.
    allow = client.post("/v1/patients", headers=TH, json={
        "first_name": "X", "phone": "9000000000", "age_years": 1})
    assert allow.status_code == 201  # telecaller holds patient.add

    # ...but the matrix still fences off everything outside their job.
    assert client.post("/v1/staff/invite", headers=TH, json={
        "name": "Nope", "phone": "9822200011", "role": "telecaller"}).status_code == 403
    assert client.delete(
        f"/v1/patients/{allow.json()['id']}", headers=TH).status_code == 403


def test_telecaller_patient_visibility_and_assignment(client):
    H = _bootstrap_main_doctor(client)
    
    # 1. Invite and activate telecaller Nina
    inv = client.post("/v1/staff/invite", headers=H, json={
        "name": "Nina", "phone": "9811122299", "role": "telecaller"})
    assert inv.status_code == 201
    icode = inv.json()["dev_invite_code"]
    staff_id = inv.json()["staff_id"]
    iotp = client.post("/v1/auth/otp/send", json={"phone": "9811122299", "purpose": "invite"}).json()["dev_code"]
    iproof = client.post("/v1/auth/otp/verify", json={"phone": "9811122299", "code": iotp, "purpose": "invite"}).json()["otp_token"]
    client.post("/v1/staff/accept-invite", json={
        "phone": "9811122299", "invite_code": icode, "otp_token": iproof, "pin": "4321"})
    
    t_headers = {"Authorization": f"Bearer {client.post('/v1/auth/login', json={'phone': '9811122299', 'pin': '4321'}).json()['access_token']}"}

    # 2. Add an online patient assigned to telecaller Nina
    p_assigned = client.post("/v1/patients", headers=H, json={
        "first_name": "Online Assigned", "phone": "9999988888", "age_years": 30,
        "patient_type": "online", "assigned_telecaller_id": staff_id
    })
    assert p_assigned.status_code == 201
    p_assigned_id = p_assigned.json()["id"]
    assert p_assigned.json()["patient_status"] == "lead"

    # 3. Add an in-clinic patient not assigned to any telecaller
    p_unassigned = client.post("/v1/patients", headers=H, json={
        "first_name": "Clinic Unassigned", "phone": "9999977777", "age_years": 25,
        "patient_type": "clinic"
    })
    assert p_unassigned.status_code == 201
    p_unassigned_id = p_unassigned.json()["id"]

    # 4. Verify CallAssignment was automatically created for p_assigned
    my_calls = client.get("/v1/my/calls", headers=t_headers).json()
    assert len(my_calls) == 1
    assert my_calls[0]["patient_id"] == p_assigned_id

    # 5. Verify visibility: main doctor should see both patients
    all_patients_doc = client.get("/v1/patients", headers=H).json()
    doc_patient_ids = {pat["id"] for pat in all_patients_doc}
    assert p_assigned_id in doc_patient_ids
    assert p_unassigned_id in doc_patient_ids

    # 6. Verify visibility: telecaller Nina should only see the patient assigned to her
    all_patients_tc = client.get("/v1/patients", headers=t_headers).json()
    assert len(all_patients_tc) == 1
    assert all_patients_tc[0]["id"] == p_assigned_id

    # 7. Verify direct access restrictions: telecaller Nina can access her assigned patient but not the unassigned one
    assert client.get(f"/v1/patients/{p_assigned_id}", headers=t_headers).status_code == 200
    assert client.get(f"/v1/patients/{p_unassigned_id}", headers=t_headers).status_code == 403

    # 8. Assign p_unassigned to Nina via call list builder flow
    assign_res = client.post("/v1/call-assignments", headers=H, json={
        "patient_ids": [p_unassigned_id],
        "telecaller_id": staff_id,
        "call_date": "2026-07-25"
    })
    assert assign_res.status_code == 201

    # 9. Verify patient type and telecaller assignment updated on patient record
    p_b_updated = client.get(f"/v1/patients/{p_unassigned_id}", headers=H).json()
    assert p_b_updated["assigned_telecaller_id"] == staff_id
    assert p_b_updated["patient_type"] == "online"

    # 10. Verify Nina can now see the second patient as well
    all_patients_tc_2 = client.get("/v1/patients", headers=t_headers).json()
    assert len(all_patients_tc_2) == 2
    tc_patient_ids = {pat["id"] for pat in all_patients_tc_2}
    assert p_assigned_id in tc_patient_ids
    assert p_unassigned_id in tc_patient_ids
    assert client.get(f"/v1/patients/{p_unassigned_id}", headers=t_headers).status_code == 200


def _invite_activate(client, H, name, phone, role, pin):
    inv = client.post("/v1/staff/invite", headers=H, json={"name": name, "phone": phone, "role": role})
    assert inv.status_code == 201, inv.text
    icode = inv.json()["dev_invite_code"]
    staff_id = inv.json()["staff_id"]
    iotp = client.post("/v1/auth/otp/send", json={"phone": phone, "purpose": "invite"}).json()["dev_code"]
    iproof = client.post("/v1/auth/otp/verify", json={"phone": phone, "code": iotp, "purpose": "invite"}).json()["otp_token"]
    client.post("/v1/staff/accept-invite", json={
        "phone": phone, "invite_code": icode, "otp_token": iproof, "pin": pin})
    tok = client.post("/v1/auth/login", json={"phone": phone, "pin": pin}).json()["access_token"]
    return staff_id, {"Authorization": f"Bearer {tok}"}


def test_assistant_doctor_and_telecaller_assignment_visibility(client):
    """The exact scenario: staff assigns one patient to a telecaller and another to
    an assistant doctor; each only sees their assigned patient."""
    H = _bootstrap_main_doctor(client)

    asst_id, asst_h = _invite_activate(client, H, "Dr Bina", "9700111000", "assistant_doctor", "1111")
    tc_id, tc_h = _invite_activate(client, H, "Nina TC", "9811100000", "telecaller", "2222")

    # Staff (main doctor) adds a telecaller-assigned online lead
    lead = client.post("/v1/patients", headers=H, json={
        "first_name": "Tele Lead", "phone": "9900000001", "age_years": 40,
        "patient_type": "online", "assigned_telecaller_id": tc_id})
    assert lead.status_code == 201, lead.text
    lead_id = lead.json()["id"]

    # Staff adds an in-clinic patient assigned to the assistant doctor
    clinic_p = client.post("/v1/patients", headers=H, json={
        "first_name": "Clinic Case", "phone": "9900000002", "age_years": 35,
        "patient_type": "clinic", "assigned_doctor_id": asst_id})
    assert clinic_p.status_code == 201, clinic_p.text
    clinic_id = clinic_p.json()["id"]
    assert clinic_p.json()["patient_status"] == "active"

    # Assistant doctor sees ONLY the clinic patient assigned to them
    asst_list = client.get("/v1/patients", headers=asst_h).json()
    assert [p["id"] for p in asst_list] == [clinic_id]
    assert client.get(f"/v1/patients/{clinic_id}", headers=asst_h).status_code == 200
    assert client.get(f"/v1/patients/{lead_id}", headers=asst_h).status_code == 403

    # Telecaller sees ONLY the lead assigned to them
    tc_list = client.get("/v1/patients", headers=tc_h).json()
    assert [p["id"] for p in tc_list] == [lead_id]
    assert client.get(f"/v1/patients/{clinic_id}", headers=tc_h).status_code == 403

    # Invalid assignment target is rejected
    bad = client.post("/v1/patients", headers=H, json={
        "first_name": "Bad", "phone": "9900000003", "age_years": 20,
        "patient_type": "clinic", "assigned_doctor_id": tc_id})  # telecaller isn't a doctor
    assert bad.status_code == 400


"""Module B end to end: lead → call → AI coaching → onboarded → reports (§3.9).

Runs the whole funnel through the HTTP API with four real users (main doctor,
receptionist, two telecallers), then drives the 19:00 and Saturday-17:00 jobs
and checks what each role is allowed to read.
"""
import io
from datetime import datetime, time, timedelta

from helpers import add_staff, register_clinic

from app.reporting import IST, ist_now, ist_today, week_window


def working_day() -> "datetime.date":
    """A deterministic Mon–Sat day inside the current week.

    The suite must not behave differently depending on which day it runs — and
    today may well be a Sunday, when the daily job legitimately does nothing.
    """
    monday, _ = week_window(ist_today())
    return monday


def called_at_iso(day, hour: int = 10) -> str:
    """`day` at `hour` IST, clamped so the call is never in the future."""
    moment = min(datetime.combine(day, time(hour), tzinfo=IST), ist_now() - timedelta(minutes=1))
    return moment.isoformat()


def _recording() -> dict:
    return {"file": ("call.m4a", io.BytesIO(b"fake-audio-bytes"), "audio/m4a")}


def _clinic_with_team(client):
    doc = register_clinic(client, name="Shanti Homeo", prefix="SHC",
                          doctor="Dr Meera", doctor_phone="9825011111", pin="1111")
    rec = add_staff(client, doc["h"], name="Rita Reception", phone="9700000010",
                    role="receptionist", pin="2222")
    tc1 = add_staff(client, doc["h"], name="Nina", phone="9811100010",
                    role="telecaller", pin="3333")
    tc2 = add_staff(client, doc["h"], name="Kiran", phone="9811100011",
                    role="telecaller", pin="4444")
    return doc, rec, tc1, tc2


def _add_lead(client, rec, name, phone, disease_id=None):
    body = {"first_name": name, "phone": phone, "age_years": 33,
            "patient_type": "online", "lead_source": "phone_enquiry"}
    if disease_id:
        body["primary_disease_id"] = disease_id
    r = client.post("/v1/patients", headers=rec["h"], json=body)
    assert r.status_code == 201, r.text
    assert r.json()["patient_status"] == "lead"
    return r.json()


def test_full_telecalling_funnel_and_reports(client):
    doc, rec, tc1, tc2 = _clinic_with_team(client)
    day = working_day()
    today = day.isoformat()
    disease = client.get("/v1/diseases", headers=rec["h"]).json()[0]

    # --- Receptionist builds tomorrow's (here: today's) call list -----------
    leads = [
        _add_lead(client, rec, "Asha", "9900000101", disease["id"]),
        _add_lead(client, rec, "Bhavesh", "9900000102"),
        _add_lead(client, rec, "Chirag", "9900000103"),
    ]
    assign = client.post("/v1/call-assignments", headers=rec["h"], json={
        "patient_ids": [p["id"] for p in leads], "telecaller_id": tc1["id"],
        "call_date": today})
    assert assign.status_code == 201, assign.text
    # Two were auto-assigned at creation (patient_type=online has no telecaller
    # yet, so none were) — all three land on the list now.
    my_list = client.get(f"/v1/my/calls?call_date={today}", headers=tc1["h"]).json()
    assert len(my_list) == 3
    assert {a["patient"]["first_name"] for a in my_list} == {"Asha", "Bhavesh", "Chirag"}

    # A telecaller sees only their own list.
    assert client.get(f"/v1/my/calls?call_date={today}", headers=tc2["h"]).json() == []

    # --- Telecaller works the list ----------------------------------------
    by_name = {a["patient"]["first_name"]: a for a in my_list}

    # Asha converts.
    converted_call = client.post("/v1/calls", headers=tc1["h"], json={
        "assignment_id": by_name["Asha"]["id"], "outcome": "connected",
        "onboarding_decision": "yes", "decision_note": "Ready to visit Saturday",
        "disease_id": disease["id"], "called_at": called_at_iso(day, 10)})
    assert converted_call.status_code == 201, converted_call.text

    # Bhavesh is connected but says no.
    client.post("/v1/calls", headers=tc1["h"], json={
        "assignment_id": by_name["Bhavesh"]["id"], "outcome": "connected",
        "onboarding_decision": "no", "decision_note": "Cost concern",
        "called_at": called_at_iso(day, 11)})
    # Chirag doesn't answer.
    client.post("/v1/calls", headers=tc1["h"], json={
        "assignment_id": by_name["Chirag"]["id"], "outcome": "no_answer",
        "called_at": called_at_iso(day, 12)})

    # Outcome is mandatory alongside a connected call.
    bad = client.post("/v1/calls", headers=tc1["h"], json={
        "assignment_id": by_name["Asha"]["id"], "outcome": "connected"})
    assert bad.status_code == 400

    # --- Conversion promoted the lead to a clinic patient ------------------
    asha = client.get(f"/v1/patients/{leads[0]['id']}", headers=doc["h"]).json()
    assert asha["patient_status"] == "onboarded"
    notes = client.get("/v1/notifications", headers=rec["h"]).json()
    assert any(n["type"] == "lead_onboarded" for n in notes), notes

    # --- Recording upload runs transcript + call-analysis ------------------
    call_id = converted_call.json()["id"]
    up = client.post(f"/v1/calls/{call_id}/recording", headers=tc1["h"], files=_recording())
    assert up.status_code == 202, up.text
    detail = client.get(f"/v1/calls/{call_id}", headers=tc1["h"]).json()
    assert detail["processing_status"] == "done", detail
    analysis = detail["analysis"]
    assert analysis and analysis["transcript"]
    assert set(analysis["scores"]) == {
        "opening", "listening", "empathy", "objection_handling", "closing"}
    assert analysis["mistakes"] and analysis["game_changer_lines"]

    # --- Roles: who may read the coaching content --------------------------
    assert client.get(f"/v1/calls/{call_id}", headers=doc["h"]).status_code == 200
    # Receptionists build call lists but never read transcripts (§2 matrix).
    assert client.get(f"/v1/calls/{call_id}", headers=rec["h"]).status_code == 403
    # A telecaller cannot open a colleague's call.
    assert client.get(f"/v1/calls/{call_id}", headers=tc2["h"]).status_code == 403

    # --- 19:00 daily job ---------------------------------------------------
    run = client.post(f"/v1/reports/run?job=daily&for_date={today}", headers=doc["h"])
    assert run.status_code == 200, run.text
    assert run.json()["daily_reports"] == 1  # only Nina made calls
    assert run.json()["digests"] == 1

    reports = client.get("/v1/my/reports?report_type=daily", headers=tc1["h"]).json()
    assert len(reports) == 1
    daily = reports[0]
    m = daily["metrics"]
    assert m["calls_logged"] == 3
    assert m["calls_connected"] == 2
    assert m["conversions"] == 1
    assert m["conversion_rate"] == 50.0  # 1 of 2 connected
    assert "Daily report" in daily["content"]
    assert "Conversion rate" in daily["content"]
    assert daily["call_references"]

    # Kiran made no calls, so has no report.
    assert client.get("/v1/my/reports", headers=tc2["h"]).json() == []

    # Metrics rollup powers the growth graphs.
    metrics = client.get("/v1/my/metrics", headers=tc1["h"]).json()
    assert len(metrics) == 1
    assert metrics[0]["conversions"] == 1
    assert metrics[0]["avg_scores"]

    # --- Main doctor's evening digest (§11.7) ------------------------------
    digests = client.get("/v1/reports/digests", headers=doc["h"]).json()
    assert len(digests) == 1
    assert "Telecalling digest" in digests[0]["content"]
    assert "Nina" in digests[0]["content"]
    assert "Asha" in digests[0]["content"]  # onboarded today
    assert digests[0]["metrics"]["conversions"] == 1
    # Telecallers don't get the clinic-wide digest in their own report list.
    assert all(r["report_type"] != "digest"
               for r in client.get("/v1/my/reports", headers=tc1["h"]).json())

    # --- Saturday 17:00 weekly job -----------------------------------------
    wk = client.post(f"/v1/reports/run?job=weekly&for_date={today}", headers=doc["h"])
    assert wk.status_code == 200, wk.text
    assert wk.json()["weekly_reports"] == 1

    weekly = client.get("/v1/my/reports?report_type=weekly", headers=tc1["h"]).json()[0]
    first, last = week_window(day)
    assert weekly["period_start"] == first.isoformat()
    assert weekly["period_end"] == last.isoformat()
    # The weekly report must carry the chart of who actually joined the clinic.
    converted = weekly["metrics"]["converted_patients"]
    assert [p["name"] for p in converted] == ["Asha"]
    assert converted[0]["disease"] == disease["name"]
    assert "Patients converted to the clinic this week" in weekly["content"]
    assert "Asha" in weekly["content"]
    assert len(weekly["metrics"]["by_day"]) == 6  # Mon–Sat

    # --- Clinic-wide conversion chart --------------------------------------
    chart = client.get("/v1/clinic/conversion-chart?weeks=4", headers=doc["h"]).json()["weeks"]
    assert len(chart) == 4
    assert chart[-1]["conversions"] == 1
    assert chart[-1]["connected"] == 2

    # --- Report access control --------------------------------------------
    assert client.get("/v1/my/reports", headers=rec["h"]).status_code == 403
    assert client.get("/v1/clinic/conversion-chart", headers=rec["h"]).status_code == 403
    assert client.post(f"/v1/reports/run?job=daily&for_date={today}",
                       headers=rec["h"]).status_code == 403
    # Main doctor can read any telecaller's reports; a telecaller cannot.
    assert len(client.get(f"/v1/telecallers/{tc1['id']}/reports", headers=doc["h"]).json()) == 2
    assert client.get(f"/v1/telecallers/{tc1['id']}/reports",
                      headers=tc2["h"]).status_code == 403
    other = client.get("/v1/my/reports", headers=tc1["h"]).json()[0]
    assert client.get(f"/v1/my/reports/{other['id']}", headers=tc2["h"]).status_code == 403

    # --- Overview + idempotency -------------------------------------------
    overview = client.get("/v1/telecallers/overview", headers=doc["h"]).json()
    nina = next(o for o in overview if o["name"] == "Nina")
    assert nina["total_conversions"] == 1
    assert nina["conversion_rate"] == 50.0

    # Re-running the job refreshes rather than duplicates.
    client.post(f"/v1/reports/run?job=daily&for_date={today}", headers=doc["h"])
    client.post(f"/v1/reports/run?job=weekly&for_date={today}", headers=doc["h"])
    assert len(client.get("/v1/my/reports", headers=tc1["h"]).json()) == 2
    assert len(client.get("/v1/reports/digests", headers=doc["h"]).json()) == 1


def test_reports_are_scoped_per_clinic(client):
    """A second clinic's job run must not touch the first clinic's reports."""
    a_doc, a_rec, a_tc, _ = _clinic_with_team(client)
    b_doc = register_clinic(client, name="Aarogya Homeo", prefix="AHC",
                            doctor="Dr Kunal", doctor_phone="9825022222", pin="9999")
    b_tc = add_staff(client, b_doc["h"], name="Priya", phone="9811100099",
                     role="telecaller", pin="8888")

    day = working_day()
    lead = _add_lead(client, a_rec, "Asha", "9900000201")
    a_assign = client.post("/v1/call-assignments", headers=a_rec["h"], json={
        "patient_ids": [lead["id"]], "telecaller_id": a_tc["id"],
        "call_date": day.isoformat()}).json()
    assert a_assign["created"] == 1
    aid = client.get(f"/v1/my/calls?call_date={day.isoformat()}",
                     headers=a_tc["h"]).json()[0]["id"]
    client.post("/v1/calls", headers=a_tc["h"], json={
        "assignment_id": aid, "outcome": "connected", "onboarding_decision": "yes",
        "called_at": called_at_iso(day)})

    # Clinic B runs its own job: no telecaller of B made a call, so nothing is
    # produced, and clinic A's data is untouched.
    assert client.post(f"/v1/reports/run?job=daily&for_date={day.isoformat()}",
                       headers=b_doc["h"]).json() == {
        "date": day.isoformat(), "daily_reports": 0, "digests": 0}
    assert client.get("/v1/my/reports", headers=b_tc["h"]).json() == []
    assert client.get("/v1/reports/digests", headers=b_doc["h"]).json() == []

    client.post(f"/v1/reports/run?job=daily&for_date={day.isoformat()}", headers=a_doc["h"])
    assert len(client.get("/v1/my/reports", headers=a_tc["h"]).json()) == 1
    # Clinic B's doctor sees no telecallers or conversions from clinic A.
    assert [o["name"] for o in
            client.get("/v1/telecallers/overview", headers=b_doc["h"]).json()] == ["Priya"]
    b_chart = client.get("/v1/clinic/conversion-chart?weeks=1", headers=b_doc["h"]).json()
    assert b_chart["weeks"][0]["conversions"] == 0


def test_timeline_and_senior_doctor_digest(client):
    """The patient timeline merges calls and cases; seniors get the digest too."""
    doc, rec, tc1, _ = _clinic_with_team(client)
    senior = add_staff(client, doc["h"], name="Dr Anil", phone="9700000020",
                       role="senior_doctor", pin="5555")
    day = working_day()

    lead = _add_lead(client, rec, "Asha", "9900000301")
    client.post("/v1/call-assignments", headers=rec["h"], json={
        "patient_ids": [lead["id"]], "telecaller_id": tc1["id"],
        "call_date": day.isoformat()})
    aid = client.get(f"/v1/my/calls?call_date={day.isoformat()}",
                     headers=tc1["h"]).json()[0]["id"]
    client.post("/v1/calls", headers=tc1["h"], json={
        "assignment_id": aid, "outcome": "connected", "onboarding_decision": "yes",
        "decision_note": "Booking Saturday", "called_at": called_at_iso(day)})

    # The onboarded lead now gets a consultation, so the timeline has both kinds.
    case = client.post(f"/v1/patients/{lead['id']}/cases", headers=doc["h"])
    assert case.status_code == 201, case.text

    timeline = client.get(f"/v1/patients/{lead['id']}/timeline", headers=doc["h"]).json()
    kinds = [e["kind"] for e in timeline["events"]]
    assert kinds == ["case", "call"]  # newest first
    assert len(timeline["cases"]) == 1
    assert timeline["events"][1]["onboarding_decision"] == "yes"

    # The receptionist sees the consultation exists but not the telecall content.
    rec_timeline = client.get(f"/v1/patients/{lead['id']}/timeline", headers=rec["h"]).json()
    assert [e["kind"] for e in rec_timeline["events"]] == ["case"]

    # The digest is addressed to senior doctors as well as the main doctor.
    client.post(f"/v1/reports/run?job=daily&for_date={day.isoformat()}", headers=doc["h"])
    senior_digests = client.get("/v1/reports/digests", headers=senior["h"]).json()
    assert len(senior_digests) == 1
    assert "Telecalling digest" in senior_digests[0]["content"]
    # ...but not to the receptionist.
    assert client.get("/v1/reports/digests", headers=rec["h"]).status_code == 403

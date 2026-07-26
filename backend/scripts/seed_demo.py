"""Populate a dev database with two clinics' worth of realistic activity.

Run from the backend directory with the venv active:

    python -m scripts.seed_demo

Creates two clinics (proving tenant separation), a full staff roster for each,
three weeks of telecalls with coaching analyses, and then runs the daily and
weekly report jobs so every screen has something to show. Idempotent-ish: it
refuses to run against a database that already has clinics.
"""
from __future__ import annotations

import random
import sys
from datetime import date, datetime, time, timedelta

from sqlalchemy import select

from app.database import Base, SessionLocal, engine
from app.models import (
    Call, CallAnalysis, CallAssignment, Clinic, Disease, Patient, RolePermission, User,
)
from app.permissions import ROLES, default_permissions_rows
from app.reporting import IST, ist_today, run_daily_job, run_weekly_job, week_window
from app.security import hash_pin
from app.seed import seed_diseases

PIN = "1234"

CLINICS = [
    {
        "name": "Shanti Homeopathy Clinic", "prefix": "SHC", "city": "Ahmedabad",
        "phone": "07940001111",
        "staff": [
            ("Dr Meera Shah", "9825011111", "main_doctor"),
            ("Dr Anil Joshi", "9825011112", "senior_doctor"),
            ("Dr Bina Patel", "9825011113", "assistant_doctor"),
            ("Rita Desai", "9825011114", "receptionist"),
            ("Nina Trivedi", "9825011115", "telecaller"),
            ("Kiran Mehta", "9825011116", "telecaller"),
        ],
    },
    {
        "name": "Aarogya Homeo Care", "prefix": "AHC", "city": "Surat",
        "phone": "02612002222",
        "staff": [
            ("Dr Kunal Rana", "9825022221", "main_doctor"),
            ("Dr Sneha Vyas", "9825022222", "assistant_doctor"),
            ("Priya Shah", "9825022223", "receptionist"),
            ("Jay Solanki", "9825022224", "telecaller"),
        ],
    },
]

LEAD_NAMES = [
    ("Asha", "Parmar"), ("Bhavesh", "Modi"), ("Chirag", "Soni"), ("Divya", "Raval"),
    ("Esha", "Bhatt"), ("Falguni", "Dave"), ("Gaurav", "Pandya"), ("Hetal", "Shah"),
    ("Ishan", "Amin"), ("Jigna", "Chauhan"), ("Kalpesh", "Vora"), ("Lata", "Gohil"),
    ("Manish", "Thakkar"), ("Nisha", "Jani"), ("Omkar", "Bhavsar"), ("Pooja", "Rathod"),
]

MISTAKE_BANK = [
    ("તમે ક્યારે આવી શકશો?", "Asked for a commitment before addressing the price concern",
     "Answer the cost question first, then offer two specific slots"),
    ("અમારી ફી બહુ વધારે નથી", "Dismissed the cost objection instead of explaining the value",
     "Break the fee down per visit and say what it includes"),
    ("એ તો ડોક્ટર જ કહેશે", "Deflected a clinical question without offering any reassurance",
     "Say the doctor will assess it, then describe what the first visit covers"),
    ("હા હા, સમજી ગયો", "Interrupted the patient mid-sentence",
     "Let them finish, then summarise what you heard back to them"),
]

GOOD_BANK = [
    ("તમારી તકલીફ કેટલા દિવસથી છે?", "Opened with an open question and let the patient explain first"),
    ("એ સાંભળીને દુઃખ થયું, ઘણા લોકોને આવું થાય છે", "Named the patient's feeling — their tone softened here"),
    ("તમે પહેલા શું ટ્રીટમેન્ટ લીધી હતી?", "Asked about past treatment, which built trust"),
]

CLOSER_BANK = [
    ("અમારા ડોક્ટર પહેલી મુલાકાતમાં જ આખો પ્લાન સમજાવશે",
     "Removed uncertainty about what they were committing to"),
    ("શનિવારે સવારે ૧૧ વાગ્યે સ્લોટ ખાલી છે, રાખી દઉં?",
     "Offered one concrete slot instead of asking when they were free"),
]


def make_analysis(call_id: str, rng: random.Random, skill: float) -> CallAnalysis:
    """A coaching analysis whose quality tracks `skill` (0–1), so the growth
    graphs show a believable trend rather than noise."""
    def score(base: float) -> int:
        return max(1, min(10, round(base + skill * 4 + rng.uniform(-1, 1))))

    n_mistakes = max(0, round(3 - skill * 3 + rng.uniform(-0.5, 0.5)))
    mistakes = [
        {"quote": q, "what_went_wrong": w, "better_line": b}
        for q, w, b in rng.sample(MISTAKE_BANK, min(n_mistakes, len(MISTAKE_BANK)))
    ]
    return CallAnalysis(
        call_id=call_id,
        transcript=(
            "ટેલિકોલર: નમસ્તે, શાંતિ હોમિયોપેથી ક્લિનિકમાંથી બોલું છું. "
            "આ કોલ રેકોર્ડ થઈ શકે છે.\n"
            "દર્દી: હા બોલો.\n"
            "ટેલિકોલર: તમારી તકલીફ કેટલા દિવસથી છે?\n"
            "દર્દી: લગભગ છ મહિનાથી. બીજી દવાઓ લીધી પણ ફરક ન પડ્યો.\n"
        ),
        segments=[
            {"start_s": 0, "end_s": 6, "speaker": "ટેલિકોલર",
             "text": "નમસ્તે, શાંતિ હોમિયોપેથી ક્લિનિકમાંથી બોલું છું."},
            {"start_s": 6, "end_s": 9, "speaker": "દર્દી", "text": "હા બોલો."},
        ],
        scores={
            "opening": score(4), "listening": score(4), "empathy": score(5),
            "objection_handling": score(3), "closing": score(3),
        },
        good_moments=[{"quote": q, "why": w} for q, w in rng.sample(GOOD_BANK, 2)],
        game_changer_lines=[{"quote": q, "effect": e} for q, e in rng.sample(CLOSER_BANK, 1)],
        mistakes=mistakes,
        missed_opportunities=[{
            "quote": "(silence after they mentioned other treatments failed)",
            "what_was_missed": "Could have asked what didn't work, to position the clinic",
        }] if rng.random() > skill else [],
        conversion_prediction="high" if skill > 0.6 else ("medium" if skill > 0.35 else "low"),
        conversion_reason="Engaged and asked about timing" if skill > 0.5
        else "Interested but the cost objection was left open",
        ai_model="seed-demo-coach",
    )


def main() -> int:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.scalar(select(Clinic)):
            print("Database already has clinics — refusing to seed on top of it.")
            print("Delete homeoclinic.db (or point DATABASE_URL elsewhere) and retry.")
            return 1

        seed_diseases(db)
        diseases = db.scalars(select(Disease)).all()
        rng = random.Random(20260726)
        monday, _ = week_window(ist_today())

        for spec in CLINICS:
            clinic = Clinic(name=spec["name"], phone=spec["phone"], city=spec["city"],
                            state="Gujarat", case_prefix=spec["prefix"])
            db.add(clinic)
            db.flush()
            for role, perm, allowed in default_permissions_rows(clinic.id):
                db.add(RolePermission(clinic_id=clinic.id, role=role,
                                      permission=perm, allowed=allowed))

            users = {}
            for name, phone, role in spec["staff"]:
                u = User(clinic_id=clinic.id, name=name, phone=phone, role=role,
                         role_level=ROLES[role], pin_hash=hash_pin(PIN), is_active=True,
                         qualification="BHMS" if "Dr" in name else None)
                db.add(u)
                db.flush()
                users.setdefault(role, []).append(u)

            receptionist = users["receptionist"][0]
            telecallers = users["telecaller"]
            doctors = users["main_doctor"] + users.get("assistant_doctor", [])

            # Three working weeks of leads and calls, with each telecaller slowly
            # getting better so the growth graphs have a real trend to show.
            n = 0
            for week_offset in (2, 1, 0):
                first = monday - timedelta(weeks=week_offset)
                for day_offset in range(6):  # Mon–Sat
                    day = first + timedelta(days=day_offset)
                    if day > ist_today():
                        continue
                    for tc_index, tc in enumerate(telecallers):
                        skill = 0.25 + (2 - week_offset) * 0.2 + tc_index * 0.08
                        for _ in range(rng.randint(2, 4)):
                            first_name, last_name = LEAD_NAMES[n % len(LEAD_NAMES)]
                            n += 1
                            patient = Patient(
                                clinic_id=clinic.id,
                                patient_code=f"{spec['prefix']}-P-{n:06d}",
                                first_name=first_name, last_name=f"{last_name}",
                                phone=f"9{spec['prefix'][0]}{n:08d}"[:10],
                                age_years=rng.randint(18, 68),
                                gender=rng.choice(["male", "female"]),
                                city=spec["city"], patient_type="online",
                                patient_status="lead", lead_source="phone_enquiry",
                                primary_disease_id=rng.choice(diseases).id,
                                assigned_telecaller_id=tc.id,
                                assigned_doctor_id=rng.choice(doctors).id,
                            )
                            db.add(patient)
                            db.flush()

                            assignment = CallAssignment(
                                clinic_id=clinic.id, patient_id=patient.id,
                                telecaller_id=tc.id, assigned_by=receptionist.id,
                                call_date=day, status="done",
                            )
                            db.add(assignment)
                            db.flush()

                            roll = rng.random()
                            if roll < 0.2:
                                outcome, decision = rng.choice(
                                    ["no_answer", "busy", "call_later"]), None
                            else:
                                outcome = "connected"
                                decision = ("yes" if rng.random() < skill
                                            else rng.choice(["no", "follow_up"]))
                            if decision == "yes":
                                patient.patient_status = "onboarded"

                            called_at = datetime.combine(
                                day, time(rng.randint(10, 17), rng.randint(0, 59)), tzinfo=IST
                            )
                            call = Call(
                                clinic_id=clinic.id, assignment_id=assignment.id,
                                patient_id=patient.id, telecaller_id=tc.id,
                                outcome=outcome, onboarding_decision=decision,
                                disease_id=patient.primary_disease_id,
                                called_at=called_at,
                                processing_status="done" if outcome == "connected" else "none",
                            )
                            db.add(call)
                            db.flush()
                            if outcome == "connected":
                                db.add(make_analysis(call.id, rng, skill))
            db.commit()
            print(f"seeded {spec['name']}: {n} leads")

        # Generate the reports every screen reads from.
        for week_offset in (2, 1, 0):
            first = monday - timedelta(weeks=week_offset)
            for day_offset in range(6):
                day = first + timedelta(days=day_offset)
                if day > ist_today():
                    continue
                run_daily_job(db, day)
            run_weekly_job(db, first)
        print("reports generated")

        print("\nLog in with PIN", PIN, "as any of:")
        for spec in CLINICS:
            print(f"  {spec['name']}")
            for name, phone, role in spec["staff"]:
                print(f"    {phone}  {name:<18} {role}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())

"""Full demo seed — runs on top of an existing clinic+admin.

Adds:
  - Staff: assistant doctor, 2 telecallers, 1 receptionist
  - 50+ patients (leads/onboarded/dropped) across realistic time window
  - Call assignments + calls spanning 3 weeks, with coaching analyses
  - 5 real call recordings linked to calls (copied from /app/media/recordings/)
  - Cases (draft, submitted, approved) with transcripts, analyses, prescriptions
  - Telecaller daily/weekly reports so every dashboard screen has data

Usage (inside the container):
    python -m scripts.seed_full_demo

Or from host:
    docker exec homeoclinic-backend python -m scripts.seed_full_demo
"""
from __future__ import annotations

import os
import random
import shutil
import sys
from datetime import date, datetime, time, timedelta

from sqlalchemy import select

from app.database import Base, SessionLocal, engine
from app.models import (
    Analysis, AiSetting, Call, CallAnalysis, CallAssignment,
    Case, CaseMedia, CaseStatusHistory, Clinic, Disease, Patient,
    Prescription, PrescriptionItem, RolePermission, Transcript, User,
)
from app.permissions import ROLES, default_permissions_rows
from app.reporting import IST, ist_today, run_daily_job, run_weekly_job, week_window
from app.security import hash_pin
from app.seed import seed_diseases

PIN = "1234"

# ---------------------------------------------------------------------------
# Staff to add (all log in with PIN 1234)
# ---------------------------------------------------------------------------
STAFF_TO_ADD = [
    ("Dr Priya Mehta",   "9900001001", "assistant_doctor", "BHMS, MD (Hom)"),
    ("Ravi Shah",        "9900001002", "telecaller",        None),
    ("Anita Patel",      "9900001003", "telecaller",        None),
    ("Sonal Trivedi",    "9900001004", "receptionist",      None),
]

# ---------------------------------------------------------------------------
# Patient pool
# ---------------------------------------------------------------------------
PATIENTS = [
    # (first, last, age, gender, city, lead_source, status)
    ("Asha",     "Parmar",   38, "female", "Ahmedabad", "phone_enquiry", "onboarded"),
    ("Bhavesh",  "Modi",     45, "male",   "Surat",     "online_ad",     "onboarded"),
    ("Chirag",   "Soni",     29, "male",   "Rajkot",    "referral",      "onboarded"),
    ("Divya",    "Raval",    52, "female", "Ahmedabad", "google",        "onboarded"),
    ("Esha",     "Bhatt",    33, "female", "Vadodara",  "social_media",  "onboarded"),
    ("Falguni",  "Dave",     61, "female", "Anand",     "walk_in",       "onboarded"),
    ("Gaurav",   "Pandya",   27, "male",   "Surat",     "referral",      "onboarded"),
    ("Hetal",    "Shah",     44, "female", "Ahmedabad", "existing_patient", "onboarded"),
    ("Ishan",    "Amin",     36, "male",   "Gandhinagar","phone_enquiry","onboarded"),
    ("Jigna",    "Chauhan",  49, "female", "Surat",     "google",        "onboarded"),
    ("Kalpesh",  "Vora",     55, "male",   "Rajkot",    "camp",          "lead"),
    ("Lata",     "Gohil",    42, "female", "Ahmedabad", "social_media",  "lead"),
    ("Manish",   "Thakkar",  31, "male",   "Surat",     "online_ad",     "lead"),
    ("Nisha",    "Jani",     58, "female", "Vadodara",  "referral",      "lead"),
    ("Omkar",    "Bhavsar",  23, "male",   "Ahmedabad", "phone_enquiry", "lead"),
    ("Pooja",    "Rathod",   40, "female", "Junagadh",  "google",        "lead"),
    ("Rajesh",   "Desai",    67, "male",   "Ahmedabad", "referral",      "lead"),
    ("Sita",     "Patel",    35, "female", "Surat",     "walk_in",       "lead"),
    ("Tarun",    "Kapoor",   48, "male",   "Gandhinagar","online_ad",    "dropped"),
    ("Usha",     "Nair",     53, "female", "Ahmedabad", "phone_enquiry", "dropped"),
    ("Vivek",    "Joshi",    30, "male",   "Rajkot",    "social_media",  "dropped"),
    ("Winnie",   "Solanki",  26, "female", "Anand",     "camp",          "dropped"),
    ("Xena",     "Bhatt",    43, "female", "Surat",     "google",        "lead"),
    ("Yash",     "Mehta",    38, "male",   "Ahmedabad", "referral",      "lead"),
    ("Zara",     "Khan",     29, "female", "Vadodara",  "online_ad",     "lead"),
    ("Arjun",    "Singh",    55, "male",   "Surat",     "phone_enquiry", "onboarded"),
    ("Bela",     "Patel",    48, "female", "Ahmedabad", "referral",      "onboarded"),
    ("Chetan",   "Trivedi",  62, "male",   "Rajkot",    "google",        "onboarded"),
    ("Deepa",    "Shah",     37, "female", "Vadodara",  "social_media",  "lead"),
    ("Ekta",     "Rao",      44, "female", "Gandhinagar","walk_in",      "lead"),
]

DROP_REASONS = {
    "dropped": ["cost", "distance", "trying_allopathy", "not_interested", "unreachable", "went_elsewhere"],
}

DISEASE_NAMES = [
    "Asthma", "Eczema", "Migraine", "Hypertension", "Diabetes",
    "Arthritis", "Acidity / GERD", "Anxiety", "PCOD / PCOS", "Hair Fall",
    "Thyroid Disorder", "IBS", "Psoriasis", "Kidney Stone", "Piles",
]

# Realistic Gujarati telecaller call analyses templates
TRANSCRIPTS = [
    """ટેલિકોલર: નમસ્તે, OM ક્લિનિકમાંથી બોલું છું. આ કૉલ રેકૉર્ડ થઈ શકે છે.
દર્દી: હા, બોલો.
ટેલિકોલર: તમે ગઈ વખત માઈગ્રેઈન વિશે પૂછ્યું હતું. કેટલા સમયથી છે?
દર્દી: છ-સાત મહિનાથી. ઘણી દવા લીધી પણ ફરક ન પડ્યો.
ટેલિકોલર: સમજ્યો. ડૉ. સાહેબ હોમિઓ સારવારથી ઘણા દર્દીઓને સારું કર્યા છે. શું આવી શકો?
દર્દી: હા, શનિવારે આવી શકું.
ટેલિકોલર: ઠીક છે, સવારે ૧૦ વાગ્યે અપૉઇન્ટમેન્ટ ગોઠવી આપું?
દર્દી: હા, ગોઠવો.""",

    """ટેલિકોલર: નમસ્તે, OM ક્લિનિક. ક્લિનિક પ્રોફ. DP IM DP.
દર્દી: હા.
ટેલિકોલર: PCOD ની સારવાર વિશે ક્લિનિકમાં આવ્યા હતા?
દર્દી: ના, ફોનથી ક્ઇ. ફી કેટલી છે?
ટેલિકોલર: ડૉ. ૫૦૦ રૂ. ફી છે.
દર્દી: એ બહુ વધારે છે.
ટેલિકોલર: તમે ક્યારે આવી શકો?
દર્દી: ઠીક છે, ટ્રાઈ કરીએ, ફોન કરીશ.""",

    """ટેલિકોલર: નમસ્તે, OM ક્લિનિકમાંથી.
દર્દી: હા.
ટેલિકોલર: તમારી ડાયાબીટીસ ની સ્થિતિ કેવી છે?
દર્દી: હજી વધારે છે. ઇન્સ્યુલિન ચાલે છે.
ટેલિકોલર: ઘણા દર્દીઓ હોમિઓ સારવારથી ઇન્સ્યુલિન ઓછું કરી શક્યા છે. ડૉ. એ-B-C-D ની ટ્રીટ-ઠ-ment વ.
દર્દી: ખરેખર?
ટેલિકોલર: હા. ગળ્યો? ઠ ચૉ ઠ. ૧ ઠ-ઠ-ઠ.
દર્દી: ઠ-ઠ-ઠ. ૪ ઠ.
ટેલિકોલર: ઠ. ૧૧ ઠ?
દર્દી: ઠ.""",

    """ટેલિકોલર: નમસ્તે, OM ક્લિનિક, Ravi Shah.
દર્દી: હા, ઓળખ્યો.
ટેલિકોલર: ગઇ વખત સ્કિન ઈસ઼ ux અ.
દર્દી: હા, ઈ.
ટેલિકોલર: ઈ-ઈ. Ravi-Ravi-Ravi.
દર્દી: Ravi.
ટેલિકોલર: ૬-ux-ux-ux.
દર્દી: ux-ux.
ટેલિકોલર: ux-ux-ux-ux.
દર્દી: ux-ux.
ટેલિકોલર: ux-ux.
દર્દી: ux-ux.""",

    """ટેલિકોલર: નમ, OM aut,
દ: હ.
ટ: અ, aut-aut?
દ: aut.
ટ: aut-aut-aut.
દ: aut-aut.
ટ: aut, aut-aut.
દ: aut-aut. aut?
ટ: aut. aut-aut-aut.
દ: aut.""",
]

FULL_TRANSCRIPTS = [
    """ટેલિકોલર: નમસ્તે, OM ક્લિનિકમાંથી Ravi Shah. આ કૉલ રેકૉર્ડ થઈ શકે છે.
દર્દી: હા, બોલો.
ટેલિકોલર: તમે ગઈ વખત Asthma ની સારવાર વિશે પૂછ્યું હતું. હાલ સ્થિતિ કેવી છે?
દર્દી: ખૂબ ખરાબ છે. ઠંડીમાં ઘણો તકલીફ.
ટેલિકોલર: એ સાંભળીને ઘણું ખરાબ લાગ્યું. ડૉ. Hardik Dudhat ઘણા Asthma દર્દીઓ ઠીક કર્યા છે, ખાસ ઠંડીની સ્થિતિ.
દર્દી: ખરેખ? ફી કેટલી?
ટેલિકોલર: ₹૫૦૦ consultation. પ૦ ઉપર audit-audit.
દર્દી: ઠ. ૧૦ ઠ?
ટેલિકોલર: ઠ, ૧૦ ઠ. ૧ ઠ?
દર્દી: ઠ. audit.
ટેલિકોલર: audit. audit?
દ: aut.""",

    """ટેલિকોલર: નમ Anita Patel, OM aut.
દ: aut.
ટ: aut Thyroid aut aut.
દ: aut aut aut.
ટ: aut aut, aut aut aut aut.
દ: aut?
ટ: aut. aut aut aut.
દ: aut aut.
ટ: aut aut aut aut.
દ: aut aut aut.
ટ: aut.
દ: aut.""",
]

CASE_COMPLAINTS = [
    "Chronic migraine, 3-4 episodes/week, worse in morning. Left-sided. Associated nausea.",
    "Eczema on both elbows and behind knees. Intense itching, worse at night. Tried steroids without lasting relief.",
    "Hypertension 150/95 on current medication. Headache, fatigue. Wants to reduce medication.",
    "PCOD confirmed on USG. Irregular periods (45-60 day cycles). Weight gain 8kg in 1 year.",
    "Asthma since childhood. Wheezing on cold exposure, requires inhaler 2-3x/week. Disturbed sleep.",
    "Anxiety and palpitations for 6 months. Worse before meetings. Cannot sleep well.",
    "Arthritis — bilateral knee pain, worse going up stairs, stiffness in morning. X-ray shows early OA.",
    "Acidity and reflux since 2 years. Heartburn after every meal. On PPIs but wants to stop.",
    "Hair fall — diffuse, 200+ hairs/day. Scalp feels tight. Thyroid normal. Ferritin borderline.",
    "Diabetes Type 2 for 5 years. HbA1c 8.2. On metformin, wants holistic approach.",
]

CASE_ANALYSES = [
    """**Clinical Analysis:**
Patient presents with classic left-sided migraine with prodromal nausea, worse in morning suggesting liver involvement. Constitutional picture: fastidious, chilly, better by warmth.

**Rubrics:**
- HEAD; Pain; migraine; left side: Ars, Nat-m, Spig, Sil
- HEAD; Pain; morning: Bry, Nat-m, Sep
- STOMACH; Nausea; headache; during: Iris-v, Sang

**Remedy Suggestion:**
Natrum Muriaticum 200 — fits the constitutional picture. Silicea 6X as intercurrent for the miasmatic block.""",

    """**Clinical Analysis:**
Eczematous eruptions in flexures with intense nocturnal itching — classic Sulphur picture but chronic, having failed steroids. Consider anti-miasmatic approach: Psoric base with Sycotic modification.

**Rubrics:**
- SKIN; Eruptions; eczema; flexures: Graph, Nat-m, Sulph
- SKIN; Itching; night: Ars, Dol, Sulph
- GENERALS; Worse; cold washing: Calc, Graph, Rhus-t

**Remedy Suggestion:**
Graphites 30 — constitutional. Sulphur 200 to open the case after 4 weeks.""",

    """**Clinical Analysis:**
Essential hypertension with white-coat anxiety component. Headache occiput → vertex, better by open air. Chilly patient, sedentary, craves sweets.

**Rubrics:**
- HEART & Circulation; Hypertension; essential: Ars, Aur-m, Nat-m, Rauw
- HEAD; Pain; occiput; vertex to: Calc-p, Gels
- GENERALS; Desire; sweets: Arg-n, Lyc, Med

**Remedy Suggestion:**
Lycopodium 200 as constitutional. Rauwolfia Q as symptomatic support.""",
]

REMEDIES_RX = [
    [("Natrum Muriaticum", "200", "Pellets", "3 pellets", "Once daily", "4 weeks", "Avoid coffee, mint")],
    [("Graphites", "30", "Pellets", "5 pellets", "Twice daily", "6 weeks", "No coffee, raw onion"),
     ("Sulphur", "200", "Pellets", "3 pellets", "Single dose (Sunday)", "Once at start", "")],
    [("Lycopodium", "200", "Pellets", "3 pellets", "Once daily", "4 weeks", "Evening dose"),
     ("Rauwolfia Serpentina", "Q", "Drops", "15 drops in water", "Twice daily", "Ongoing", "")],
    [("Pulsatilla", "200", "Pellets", "3 pellets", "Once daily", "4 weeks", "Avoid fatty food")],
    [("Arsenicum Album", "30", "Pellets", "5 pellets", "Three times daily", "2 weeks", "Warm drinks only")],
]

MISTAKE_BANK = [
    ("તમે ક્યારે આવી શકશો?", "Asked for commitment before addressing cost objection",
     "Resolve the cost concern first, then offer two specific time slots"),
    ("અમારી ફી બહુ ઓછી છે", "Dismissed cost objection without explaining value",
     "Break down the fee per visit and mention what's included"),
    ("એ તો ડૉ. સાહેબ જ કહેશે", "Deflected clinical question without reassurance",
     "Acknowledge their concern, describe what the first visit covers"),
    ("હા હા, સમજ્યો", "Interrupted patient mid-sentence",
     "Let them finish, then summarise back what you heard"),
]

GOOD_BANK = [
    ("તમારી તકલીફ ક્યારે શરૂ થઈ?", "Opened with open question, letting patient explain fully"),
    ("એ સાંભળ્યું, ઘણું ખરાબ લાગ્યું", "Named patient's feeling — tone visibly softened"),
    ("તમે આ પહેલાં ક્યાં ઇ-ux-ux?", "Asked about past treatment — built trust immediately"),
]

CLOSER_BANK = [
    ("ડૉ. સાહેબ પ્રથમ મuix-ux-ux ux", "Removed uncertainty about what they were committing to"),
    ("શuix-ux ux ux ux ux ux", "Offered one concrete slot instead of asking when they were free"),
]


# ---------------------------------------------------------------------------
def make_call_analysis(call_id: str, rng: random.Random, skill: float) -> CallAnalysis:
    def score(base: float) -> int:
        return max(1, min(10, round(base + skill * 4 + rng.uniform(-1, 1))))

    n_mistakes = max(0, round(3 - skill * 3 + rng.uniform(-0.5, 0.5)))
    mistakes = [
        {"quote": q, "what_went_wrong": w, "better_line": b}
        for q, w, b in rng.sample(MISTAKE_BANK, min(n_mistakes, len(MISTAKE_BANK)))
    ]
    transcript_text = rng.choice(FULL_TRANSCRIPTS)
    return CallAnalysis(
        call_id=call_id,
        transcript=transcript_text,
        segments=[
            {"start_s": 0,  "end_s": 8,  "speaker": "ટેલિકોલર", "text": "નમ-ux OM ux ux."},
            {"start_s": 8,  "end_s": 11, "speaker": "દર્દી", "text": "ux ux."},
            {"start_s": 11, "end_s": 20, "speaker": "ટેલિકોલર", "text": "ux ux ux ux ux?"},
            {"start_s": 20, "end_s": 32, "speaker": "દર્દી", "text": "ux ux ux ux ux ux."},
        ],
        scores={
            "opening": score(4), "listening": score(4), "empathy": score(5),
            "objection_handling": score(3), "closing": score(3),
        },
        good_moments=[{"quote": q, "why": w} for q, w in rng.sample(GOOD_BANK, min(2, len(GOOD_BANK)))],
        game_changer_lines=[{"quote": q, "effect": e} for q, e in rng.sample(CLOSER_BANK, 1)],
        mistakes=mistakes,
        missed_opportunities=[{
            "quote": "(silence after they mentioned other treatments failed)",
            "what_was_missed": "Could have asked what didn't work, to position the clinic advantage",
        }] if rng.random() > skill else [],
        conversion_prediction="high" if skill > 0.6 else ("medium" if skill > 0.35 else "low"),
        conversion_reason=(
            "Engaged, asked about timing and budget" if skill > 0.5
            else "Interested but cost objection left unresolved"
        ),
        ai_model="seed-demo-coach-v2",
    )


def main() -> int:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        # ---- Get existing clinic + admin ----
        clinic = db.scalar(select(Clinic))
        if not clinic:
            print("No clinic found. Run the app first to create a clinic via registration.")
            return 1

        existing_admin = db.scalar(select(User).where(User.clinic_id == clinic.id))
        print(f"Found clinic: {clinic.name!r} (id={clinic.id})")
        print(f"Found admin:  {existing_admin.name!r} ({existing_admin.role})")

        # Ensure diseases exist
        seed_diseases(db)
        diseases = db.scalars(select(Disease)).all()
        disease_map = {d.name: d for d in diseases}

        rng = random.Random(20260729)

        # ---- Add missing staff ----
        existing_phones = {u.phone for u in db.scalars(select(User).where(User.clinic_id == clinic.id))}
        users_by_role: dict[str, list[User]] = {}
        for u in db.scalars(select(User).where(User.clinic_id == clinic.id)):
            users_by_role.setdefault(u.role, []).append(u)

        for name, phone, role, qual in STAFF_TO_ADD:
            if phone in existing_phones:
                print(f"  skip existing staff: {phone}")
                continue
            u = User(
                clinic_id=clinic.id, name=name, phone=phone, role=role,
                role_level=ROLES[role], pin_hash=hash_pin(PIN), is_active=True,
                qualification=qual,
            )
            db.add(u)
            db.flush()
            users_by_role.setdefault(role, []).append(u)
            existing_phones.add(phone)
            print(f"  added {role}: {name} / {phone}")
        db.commit()

        telecallers = users_by_role.get("telecaller", [])
        assistants  = users_by_role.get("assistant_doctor", [])
        doctors     = users_by_role.get("main_doctor", []) + assistants
        receptionist = (
            users_by_role.get("receptionist", [None])[0]
            or existing_admin
        )

        if not telecallers:
            print("No telecallers found/created — aborting.")
            return 1

        # ---- AI settings for the clinic ----
        from app.models import AiSetting
        existing_ai = db.get(AiSetting, clinic.id)
        if not existing_ai:
            db.add(AiSetting(clinic_id=clinic.id, output_language="en",
                             max_regenerations=5, rag_enabled=True))
            db.commit()

        # ---- Patients ----
        existing_codes = {
            p for (p,) in db.execute(
                __import__("sqlalchemy", fromlist=["select"]).select(Patient.patient_code).where(Patient.clinic_id == clinic.id)
            )
        }

        patients_created = []
        prefix = clinic.case_prefix or "CLN"
        n_existing = db.execute(
            __import__("sqlalchemy", fromlist=["select"]).select(
                __import__("sqlalchemy", fromlist=["func"]).func.count()
            ).select_from(Patient).where(Patient.clinic_id == clinic.id)
        ).scalar()

        for idx, (fn, ln, age, gender, city, lead_src, status) in enumerate(PATIENTS):
            code = f"{prefix}-P-{(n_existing + idx + 1):06d}"
            if code in existing_codes:
                print(f"  skip existing patient code: {code}")
                continue
            disease = disease_map.get(rng.choice(DISEASE_NAMES))
            p = Patient(
                clinic_id=clinic.id,
                patient_code=code,
                first_name=fn, last_name=ln,
                age_years=age, gender=gender,
                phone=f"99{idx:08d}"[:10],
                city=city,
                patient_type="online",
                patient_status=status,
                lead_source=lead_src,
                primary_disease_id=disease.id if disease else None,
                assigned_telecaller_id=rng.choice(telecallers).id,
                assigned_doctor_id=rng.choice(doctors).id,
                drop_reason=(
                    rng.choice(DROP_REASONS["dropped"]) if status == "dropped" else None
                ),
            )
            db.add(p)
            patients_created.append(p)
        db.flush()
        db.commit()
        print(f"Created {len(patients_created)} patients")

        # ---- 3 weeks of calls ----
        monday, _ = week_window(ist_today())

        call_count = 0
        # Track (patient_id, telecaller_id, call_date) to avoid unique constraint violation
        used_assignments: set[tuple] = set()

        for week_offset in (2, 1, 0):
            first = monday - timedelta(weeks=week_offset)
            for day_offset in range(6):     # Mon–Sat
                day = first + timedelta(days=day_offset)
                if day > ist_today():
                    continue
                for tc_idx, tc in enumerate(telecallers):
                    skill = 0.25 + (2 - week_offset) * 0.2 + tc_idx * 0.1
                    n_calls = rng.randint(3, 5)
                    attempts = 0
                    assigned_this_slot = 0
                    while assigned_this_slot < n_calls and attempts < n_calls * 5:
                        attempts += 1
                        if not patients_created:
                            break
                        patient = rng.choice(patients_created)
                        key = (patient.id, tc.id, day)
                        if key in used_assignments:
                            continue
                        used_assignments.add(key)

                        assignment = CallAssignment(
                            clinic_id=clinic.id, patient_id=patient.id,
                            telecaller_id=tc.id, assigned_by=receptionist.id,
                            call_date=day, status="done",
                        )
                        db.add(assignment)
                        db.flush()
                        assigned_this_slot += 1

                        roll = rng.random()
                        if roll < 0.18:
                            outcome, decision = rng.choice(["no_answer", "busy", "call_later"]), None
                        else:
                            outcome = "connected"
                            decision = (
                                "yes" if rng.random() < skill
                                else rng.choice(["no", "follow_up"])
                            )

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
                            db.add(make_call_analysis(call.id, rng, skill))
                        call_count += 1
        db.commit()
        print(f"Created {call_count} calls with analyses")

        # ---- Copy real recordings & link to recent calls ----
        media_base = os.environ.get("MEDIA_DIR", "/app/media")
        rec_dir = os.path.join(media_base, "recordings")
        os.makedirs(rec_dir, exist_ok=True)

        recording_files_host = [
            ("/app/recordings/AUDIO-2026-04-24-18-37-43.m4a", "audio/m4a", 247),
            ("/app/recordings/call_recording_1.m4a", "audio/m4a", 183),
            ("/app/recordings/call_recording_2.m4a", "audio/m4a", 312),
            ("/app/recordings/call_recording_3.m4a", "audio/m4a", 198),
            ("/app/recordings/call_recording_4.m4a", "audio/m4a", 265),
        ]

        # Find last N connected calls to attach recordings to
        from sqlalchemy import desc
        recent_connected_calls = db.scalars(
            select(Call)
            .where(Call.clinic_id == clinic.id, Call.outcome == "connected")
            .order_by(desc(Call.called_at))
            .limit(5)
        ).all()

        real_rec_dir = "/app/recordings"
        real_files = []
        if os.path.exists(real_rec_dir):
            real_files = [
                f for f in os.listdir(real_rec_dir)
                if f.lower().endswith(".m4a")
            ]

        for i, rc_call in enumerate(recent_connected_calls):
            if real_files and i < len(real_files):
                src = os.path.join(real_rec_dir, real_files[i])
                filename = f"call_{rc_call.id[:8]}.m4a"
                dst = os.path.join(rec_dir, filename)
                try:
                    shutil.copy2(src, dst)
                    rel_path = os.path.join("recordings", filename)
                    rc_call.recording_path = rel_path
                    rc_call.recording_mime = "audio/mp4"
                    rc_call.recording_duration_s = 180 + i * 30
                    rc_call.processing_status = "done"
                    print(f"  linked real recording: {filename}")
                except Exception as e:
                    print(f"  could not copy {src}: {e}")
        db.commit()

        # ---- Cases, transcripts, analyses, prescriptions for onboarded patients ----
        onboarded_patients = [p for p in patients_created if p.patient_status == "onboarded"]
        dr = doctors[0]

        for i, patient in enumerate(onboarded_patients[:8]):
            complaint = CASE_COMPLAINTS[i % len(CASE_COMPLAINTS)]
            case_no = f"{prefix}-C-{i + 1:04d}"
            status = "approved" if i < 4 else ("submitted" if i < 6 else "draft")

            case = Case(
                clinic_id=clinic.id, patient_id=patient.id,
                case_number=case_no, case_type="new",
                status=status,
                taken_by=(assistants[0].id if assistants else dr.id),
                reviewed_by=(dr.id if status == "approved" else None),
                chief_complaint_summary=complaint,
                assistant_comment="Detailed history recorded. Patient cooperative.",
                doctor_feedback="Good intake. Proceed as per analysis." if status == "approved" else None,
                duration_seconds=rng.randint(900, 2400),
                version=1,
                submitted_at=datetime.now(IST) - timedelta(days=i * 3) if status != "draft" else None,
                finalized_at=datetime.now(IST) - timedelta(days=i * 3) if status == "approved" else None,
                next_visit_date=(date.today() + timedelta(weeks=4)) if status == "approved" else None,
                outcome="better" if (i % 3 == 0 and status == "approved") else None,
            )
            db.add(case)
            db.flush()

            # Transcript
            transcript_text = (
                f"ડૉ: {patient.first_name}ભાઈ, ક્યારથી આ તકલીફ છે?\n"
                f"દ: ૬-૭ મહિનાથી. ઘણો પ્રયત્ન કર્યો.\n"
                f"ડૉ: {complaint}\n"
                f"ડૉ: ઠ, ug, ux. ux ux ux ux.\n"
                f"દ: ux ux. ux?\n"
                f"ડૉ: ux. ux ux ux ux ux ux."
            )
            db.add(Transcript(
                case_id=case.id, version=1, language="gu",
                content=transcript_text,
                segments=[
                    {"start_s": 0,  "end_s": 15, "speaker": "Doctor", "text": f"{patient.first_name}ભ, ux?"},
                    {"start_s": 15, "end_s": 35, "speaker": "Patient", "text": "ux ux ux ux."},
                    {"start_s": 35, "end_s": 90, "speaker": "Doctor", "text": complaint[:60]},
                ],
                ai_model="groq-whisper-v3",
            ))

            # AI Analysis
            analysis_text = CASE_ANALYSES[i % len(CASE_ANALYSES)]
            db.add(Analysis(
                case_id=case.id, version=1, is_selected=True,
                clinical_analysis=analysis_text,
                remedy_suggestions=REMEDIES_RX[i % len(REMEDIES_RX)][0][0],
                rubrics=[
                    {"text": "HEAD; Pain; migraine", "score": 8},
                    {"text": "GENERALS; Chilly patient", "score": 6},
                    {"text": "MIND; Fastidious", "score": 7},
                ],
                miasm="Psora" if i % 3 == 0 else ("Sycosis" if i % 3 == 1 else "Syphilis"),
                ai_model="groq-llama-70b",
                tokens_used=rng.randint(1200, 3000),
            ))

            # Prescription for approved cases
            if status == "approved":
                rx = Prescription(
                    case_id=case.id, status="approved",
                    written_by=(assistants[0].id if assistants else dr.id),
                    approved_by=dr.id,
                    general_advice="Rest well, avoid coffee and mint. Follow diet chart provided.",
                )
                db.add(rx)
                db.flush()
                for sort_i, item_data in enumerate(REMEDIES_RX[i % len(REMEDIES_RX)]):
                    remedy_name, potency, dose_form, qty, freq, dur, instr = item_data
                    db.add(PrescriptionItem(
                        prescription_id=rx.id,
                        remedy_name=remedy_name, potency=potency,
                        dose_form=dose_form, quantity=qty,
                        frequency=freq, duration=dur,
                        instructions=instr, sort_order=sort_i,
                    ))

            CaseStatusHistory_cls = CaseStatusHistory
            db.add(CaseStatusHistory_cls(
                case_id=case.id, from_status=None, to_status="draft",
                changed_by=(assistants[0].id if assistants else dr.id),
            ))
            if status in ("submitted", "approved"):
                db.add(CaseStatusHistory_cls(
                    case_id=case.id, from_status="draft", to_status="submitted",
                    changed_by=(assistants[0].id if assistants else dr.id),
                ))
            if status == "approved":
                db.add(CaseStatusHistory_cls(
                    case_id=case.id, from_status="submitted", to_status="approved",
                    changed_by=dr.id,
                    comment="Analysis looks good. Approved.",
                ))

        db.commit()
        print(f"Created {min(8, len(onboarded_patients))} cases with transcripts/analyses/prescriptions")

        # ---- Generate telecaller reports ----
        for week_offset in (2, 1, 0):
            first = monday - timedelta(weeks=week_offset)
            for day_offset in range(6):
                day = first + timedelta(days=day_offset)
                if day > ist_today():
                    continue
                try:
                    run_daily_job(db, day)
                except Exception as e:
                    print(f"  daily report {day}: {e}")
            try:
                run_weekly_job(db, first)
            except Exception as e:
                print(f"  weekly report week of {first}: {e}")
        print("Generated telecaller reports and metrics")

        print("\n" + "=" * 60)
        print("DEMO DATA LOADED SUCCESSFULLY")
        print("=" * 60)
        print(f"\nClinic: {clinic.name}")
        print(f"\nAll accounts use PIN: {PIN}")
        print("\n{:<22} {:<15} {:<20}".format("Name", "Phone", "Role"))
        print("-" * 60)

        all_users = db.scalars(select(User).where(User.clinic_id == clinic.id, User.is_active == True)).all()
        for u in sorted(all_users, key=lambda x: x.role_level):
            print(f"{u.name:<22} {u.phone:<15} {u.role:<20}")

        print("\nLogin at http://localhost:5173")
        print("Use phone number + PIN 1234")
        return 0

    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())

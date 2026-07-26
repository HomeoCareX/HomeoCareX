from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Disease

SEED_DISEASES = [
    ("Asthma", "અસ્થમા", "respiratory"),
    ("Allergic Rhinitis", "એલર્જિક નાસિકા", "respiratory"),
    ("Eczema", "ખરજવું", "skin"),
    ("Psoriasis", "સોરાયસિસ", "skin"),
    ("Migraine", "આધાશીશી", "neuro"),
    ("Hypertension", "બ્લડ પ્રેશર", "cardio"),
    ("Diabetes", "ડાયાબિટીસ", "endocrine"),
    ("Thyroid Disorder", "થાઇરોઇડ", "endocrine"),
    ("Arthritis", "સંધિવા", "musculoskeletal"),
    ("Acidity / GERD", "એસિડિટી", "gastro"),
    ("IBS", "આંતરડાની તકલીફ", "gastro"),
    ("Anxiety", "ચિંતા", "psych"),
    ("Depression", "હતાશા", "psych"),
    ("PCOD / PCOS", "પીસીઓડી", "gynec"),
    ("Infertility", "વંધ્યત્વ", "gynec"),
    ("Kidney Stone", "કિડની સ્ટોન", "urology"),
    ("Hair Fall", "વાળ ખરવા", "skin"),
    ("Tonsillitis", "કાકડા", "ent"),
    ("Common Cold", "શરદી", "respiratory"),
    ("Piles", "હરસ", "gastro"),
]


def seed_diseases(db: Session) -> None:
    existing = db.scalar(select(func.count()).select_from(Disease))
    if existing:
        return
    for name, name_gu, cat in SEED_DISEASES:
        db.add(Disease(name=name, name_gu=name_gu, category=cat, clinic_id=None))
    db.commit()

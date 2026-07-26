"""System remedy master list (clinic_id NULL) for autocomplete and analytics.

Free-text remedy names make outcome analytics impossible — "Nat Mur", "Nat.
Mur.", "Natrum Muriaticum" and "natrum mur" are one remedy and four rows. This
seeds the polychrests plus the commonly-prescribed acutes with their standard
abbreviations so the prescription editor can bind to a canonical name.

Sources are the classical materia medica keynotes (Kent, Boericke, Allen) —
public domain, paraphrased to a one-line prompt rather than reproduced.
Clinics add their own via POST /v1/remedies (is_custom=True, clinic-scoped).
"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Remedy

CENTESIMAL = ["6C", "30C", "200C", "1M"]
LOW = ["3X", "6X", "12X", "30C"]

# (name, abbreviation, common potencies, one-line keynote)
SEED_REMEDIES: list[tuple[str, str, list[str], str]] = [
    ("Aconitum Napellus", "Acon.", ["30C", "200C"],
     "Sudden violent onset after dry cold wind or fright; restless, fears death."),
    ("Allium Cepa", "All-c.", ["6C", "30C"],
     "Streaming acrid nasal discharge with bland tears; better in open air."),
    ("Antimonium Tartaricum", "Ant-t.", ["6C", "30C"],
     "Loud rattling chest with little expectoration; drowsy, worse lying down."),
    ("Apis Mellifica", "Apis", ["30C", "200C"],
     "Rapid puffy rosy swelling, stinging burning pain; better cold, thirstless."),
    ("Argentum Nitricum", "Arg-n.", ["30C", "200C"],
     "Anticipatory anxiety with diarrhoea; craves sweets that disagree; hurried."),
    ("Arnica Montana", "Arn.", ["30C", "200C", "1M"],
     "Trauma and bruising; says he is well when clearly not; bed feels too hard."),
    ("Arsenicum Album", "Ars.", ["30C", "200C"],
     "Anxious restless prostration, burning pains better heat; midnight aggravation."),
    ("Aurum Metallicum", "Aur.", ["200C", "1M"],
     "Profound depression with suicidal disgust for life; worse at night."),
    ("Baptisia Tinctoria", "Bapt.", ["30C", "200C"],
     "Septic low fever, besotted dull face, offensive discharges, feels scattered."),
    ("Belladonna", "Bell.", ["30C", "200C"],
     "Sudden burning heat, red face, throbbing, dilated pupils; worse jar and light."),
    ("Bryonia Alba", "Bry.", ["30C", "200C"],
     "Worse from the slightest motion, wants to lie still; dryness, great thirst."),
    ("Calcarea Carbonica", "Calc.", ["200C", "1M"],
     "Chilly, flabby, sweaty head; slow dentition; craves eggs; fears loss of reason."),
    ("Calcarea Phosphorica", "Calc-p.", ["6X", "30C"],
     "Delayed bone growth and dentition, anaemic growing children, wants to go somewhere."),
    ("Cantharis", "Canth.", ["30C", "200C"],
     "Intolerable burning cutting before, during and after urination."),
    ("Carbo Vegetabilis", "Carb-v.", ["30C", "200C"],
     "Air hunger with cold breath and blue skin; wants to be fanned; bloated."),
    ("Causticum", "Caust.", ["30C", "200C"],
     "Slow progressive paralytic weakness, contractures; intense sympathy; worse dry cold."),
    ("Chamomilla", "Cham.", ["30C", "200C"],
     "Unbearable pain with anger; child quiet only when carried; one cheek red."),
    ("China Officinalis", "Chin.", ["30C", "200C"],
     "Debility after loss of fluids; periodic complaints; bloating not relieved by belching."),
    ("Cina", "Cina", ["30C", "200C"],
     "Cross irritable child, boring at the nose, worm complaints, grinds teeth."),
    ("Cocculus Indicus", "Cocc.", ["30C", "200C"],
     "Nausea and vertigo from motion or loss of sleep; worse from watching a carer."),
    ("Colocynthis", "Coloc.", ["30C", "200C"],
     "Agonising cramping abdominal pain better bending double and hard pressure."),
    ("Drosera Rotundifolia", "Dros.", ["30C", "200C"],
     "Violent spasmodic barking cough, worse after midnight and on lying down."),
    ("Dulcamara", "Dulc.", ["30C", "200C"],
     "Complaints from damp cold weather and change from warm to cold."),
    ("Eupatorium Perfoliatum", "Eup-per.", ["30C", "200C"],
     "Deep aching as if the bones would break; dengue-like fevers."),
    ("Ferrum Phosphoricum", "Ferr-p.", ["6X", "30C"],
     "Early inflammatory fever without clear Belladonna or Aconite picture."),
    ("Gelsemium Sempervirens", "Gels.", ["30C", "200C"],
     "Dull, drowsy, droopy, trembling; anticipatory diarrhoea; thirstless."),
    ("Graphites", "Graph.", ["30C", "200C"],
     "Cracked oozing honey-like eruptions in folds; chilly, stout, constipated."),
    ("Hepar Sulphuris Calcareum", "Hep.", ["6C", "30C", "200C"],
     "Exquisitely sensitive to pain, touch and cold; suppuration; splinter pains."),
    ("Hypericum Perforatum", "Hyper.", ["30C", "200C"],
     "Injury to nerve-rich parts; shooting pains along the nerve path."),
    ("Ignatia Amara", "Ign.", ["200C", "1M"],
     "Acute grief, sighing, lump in the throat, contradictory changeable symptoms."),
    ("Ipecacuanha", "Ip.", ["30C", "200C"],
     "Persistent nausea not relieved by vomiting; clean tongue; rattling cough."),
    ("Kali Bichromicum", "Kali-bi.", ["30C", "200C"],
     "Tough stringy ropy discharges; pain in small spots the patient can point to."),
    ("Kali Carbonicum", "Kali-c.", ["30C", "200C"],
     "Stitching pains, 2–4 a.m. aggravation, backache, puffy upper eyelids."),
    ("Lachesis Muta", "Lach.", ["200C", "1M"],
     "Worse after sleep, cannot bear anything tight at the throat; loquacious, jealous."),
    ("Ledum Palustre", "Led.", ["30C", "200C"],
     "Puncture wounds and insect bites; parts cold to touch yet better cold."),
    ("Lycopodium Clavatum", "Lyc.", ["200C", "1M"],
     "Right-to-left, 4–8 p.m., bloating with hunger; lacks confidence but domineering."),
    ("Magnesia Phosphorica", "Mag-p.", ["6X", "30C"],
     "Neuralgic cramping pain better heat and pressure; lightning-like."),
    ("Mercurius Solubilis", "Merc.", ["30C", "200C"],
     "Offensive breath and sweat, flabby imprinted tongue, worse at night, never well."),
    ("Natrum Muriaticum", "Nat-m.", ["200C", "1M"],
     "Silent grief, aversion to consolation, craves salt, worse 10–11 a.m., sun headache."),
    ("Nitricum Acidum", "Nit-ac.", ["30C", "200C"],
     "Splinter pains at mucocutaneous junctions; fissures; offensive urine; unforgiving."),
    ("Nux Vomica", "Nux-v.", ["30C", "200C"],
     "Irritable, chilly, over-stimulated; ineffectual urging; worse early morning."),
    ("Phosphorus", "Phos.", ["200C", "1M"],
     "Open sympathetic, fears alone and thunderstorms; bleeds easily; craves cold drinks."),
    ("Phytolacca Decandra", "Phyt.", ["30C", "200C"],
     "Hard painful glands and breasts; dark red throat; aching as if beaten."),
    ("Podophyllum Peltatum", "Podo.", ["30C", "200C"],
     "Profuse gushing painless morning diarrhoea, offensive; worse in hot weather."),
    ("Pulsatilla Nigricans", "Puls.", ["30C", "200C"],
     "Mild, weepy, wants company and open air; thirstless; bland shifting symptoms."),
    ("Rhus Toxicodendron", "Rhus-t.", ["30C", "200C"],
     "Stiff on first motion, better continued motion; restless; worse damp cold."),
    ("Ruta Graveolens", "Ruta", ["30C", "200C"],
     "Injury to periosteum and tendons; eye strain; bruised aching of the wrists."),
    ("Sepia Officinalis", "Sep.", ["200C", "1M"],
     "Indifference to loved ones, bearing-down dragging, better vigorous exercise."),
    ("Silicea", "Sil.", ["30C", "200C", "1M"],
     "Lack of vital heat, wants to expel foreign bodies, yielding but obstinate."),
    ("Spongia Tosta", "Spong.", ["30C", "200C"],
     "Dry barking croup like a saw through a board; better warm drinks."),
    ("Staphysagria", "Staph.", ["200C", "1M"],
     "Suppressed indignation, effects of humiliation; clean incised wounds; styes."),
    ("Sulphur", "Sulph.", ["200C", "1M"],
     "Burning, itching worse washing and heat of bed; 11 a.m. sinking; untidy, philosophical."),
    ("Symphytum Officinale", "Symph.", ["6C", "30C"],
     "Non-union of fractures; blunt injury to the eyeball."),
    ("Thuja Occidentalis", "Thuj.", ["200C", "1M"],
     "Warts and sycotic growths; ill effects of vaccination; fixed ideas, feels fragile."),
    ("Veratrum Album", "Verat.", ["30C", "200C"],
     "Cold sweat on the forehead with violent purging and collapse; craves ice."),
    # Commonly dispensed low-potency / mother-tincture supports.
    ("Berberis Vulgaris", "Berb.", LOW,
     "Radiating renal colic from the left kidney down the ureter; bubbling pain."),
    ("Chelidonium Majus", "Chel.", LOW,
     "Right scapular angle pain with hepatic complaints; yellow discolouration."),
    ("Crataegus Oxyacantha", "Crat.", ["Q", "6X"],
     "Cardiac tonic for feeble myocardium; used mostly in mother tincture."),
    ("Hamamelis Virginiana", "Ham.", ["6C", "30C"],
     "Passive venous bleeding, bruised soreness; varicose veins and piles."),
    ("Syzygium Jambolanum", "Syzyg.", ["Q", "6X"],
     "Diabetic thirst and polyuria; mother tincture as adjuvant."),
]


def seed_remedies(db: Session) -> int:
    """Insert any missing system remedies. Idempotent; returns rows added.

    Matches on name so a partially-seeded table (or a list that grew between
    deploys) tops up instead of duplicating.
    """
    existing = {
        name
        for (name,) in db.execute(
            select(Remedy.name).where(Remedy.clinic_id.is_(None))
        ).all()
    }
    added = 0
    for name, abbr, potencies, keynotes in SEED_REMEDIES:
        if name in existing:
            continue
        db.add(Remedy(
            name=name,
            abbreviation=abbr,
            common_potencies=potencies,
            keynotes=keynotes,
            is_custom=False,
            clinic_id=None,
        ))
        added += 1
    if added:
        db.commit()
    return added


def remedy_count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Remedy)) or 0

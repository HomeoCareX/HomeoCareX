"""Transcription + clinical-analysis pipeline (§7 of REQUIREMENTS.md).

Uses Groq (Whisper for transcription, Llama for analysis) when GROQ_API_KEY is
set. Falls back to a clearly-labeled mock so the case-recording flow can be
exercised end to end without an API key.
"""
from __future__ import annotations

import json

from .config import settings

MOCK_TRANSCRIPT_GU = (
    "ડૉક્ટર: નમસ્તે, બોલો શું તકલીફ છે?\n"
    "દર્દી: છેલ્લા ત્રણ દિવસથી શરદી અને માથાનો દુખાવો છે, સાંજે તાવ વધે છે.\n"
    "ડૉક્ટર: ઠંડી લાગે છે કે ગરમી? પાણી પીવાની ઈચ્છા કેવી છે?\n"
    "દર્દી: ઠંડી લાગે છે, પણ પાણી પીવાનું મન નથી થતું. [અસ્પષ્ટ] ગળામાં પણ દુખાવો છે.\n"
)

MOCK_SEGMENTS = [
    {"start_s": 0, "end_s": 4, "speaker": "ડૉક્ટર", "text": "નમસ્તે, બોલો શું તકલીફ છે?"},
    {"start_s": 4, "end_s": 12, "speaker": "દર્દી",
     "text": "છેલ્લા ત્રણ દિવસથી શરદી અને માથાનો દુખાવો છે, સાંજે તાવ વધે છે."},
    {"start_s": 12, "end_s": 18, "speaker": "ડૉક્ટર",
     "text": "ઠંડી લાગે છે કે ગરમી? પાણી પીવાની ઈચ્છા કેવી છે?"},
    {"start_s": 18, "end_s": 26, "speaker": "દર્દી",
     "text": "ઠંડી લાગે છે, પણ પાણી પીવાનું મન નથી થતું. ગળામાં પણ દુખાવો છે."},
]


class AiError(RuntimeError):
    pass


def ai_configured() -> bool:
    return bool(settings.groq_api_key)


def transcribe_audio(file_path: str) -> dict:
    """Returns {content, segments, ai_model, language}."""
    if not ai_configured():
        return {
            "content": MOCK_TRANSCRIPT_GU, "segments": MOCK_SEGMENTS,
            "ai_model": "mock-transcriber", "language": "gu",
        }

    try:
        from groq import Groq
    except ImportError as e:
        raise AiError("groq package not installed") from e

    client = Groq(api_key=settings.groq_api_key)
    try:
        with open(file_path, "rb") as f:
            # No `language` hint: consultations switch between Gujarati, Hindi and
            # English mid-sentence, so we let Whisper auto-detect and transcribe each
            # in its native script rather than force-transliterating everything to
            # Gujarati (which garbles non-Gujarati speech — see ai.py history).
            resp = client.audio.transcriptions.create(
                file=f,
                model=settings.groq_transcribe_model,
                temperature=0,
                response_format="verbose_json",
            )
    except Exception as e:
        raise AiError(f"Transcription failed: {e}") from e

    segments = []
    for s in getattr(resp, "segments", None) or []:
        seg = s if isinstance(s, dict) else s.__dict__
        segments.append({
            "start_s": seg.get("start"), "end_s": seg.get("end"),
            "speaker": "", "text": seg.get("text", "").strip(),
        })
    return {
        "content": resp.text, "segments": segments,
        "ai_model": settings.groq_transcribe_model,
        "language": getattr(resp, "language", None) or "mixed",
    }


ANALYSIS_PROMPT = """You are a clinical assistant to a homeopathy doctor. Read this \
doctor-patient consultation transcript (may contain Gujarati, Hindi, or English) and \
produce a structured homeopathic case analysis.

Patient: {patient_name}, age {age}, gender {gender}.

Transcript:
{transcript}

Respond with ONLY a JSON object with these exact keys:
{{
  "chief_complaint_summary": "one short line",
  "clinical_analysis": "markdown: chief complaints, history, examination findings, working diagnosis",
  "remedy_suggestions": "markdown: 2-4 candidate remedies with justification from the transcript",
  "rubrics": [{{"rubric": "...", "meaning": "..."}}],
  "miasm": "psoric | sycotic | syphilitic | tubercular | mixed"
}}"""


def analyze_transcript(transcript_text: str, patient_name: str, age, gender: str) -> dict:
    """Returns {chief_complaint_summary, clinical_analysis, remedy_suggestions, rubrics, miasm, ai_model, raw_response}."""
    if not ai_configured():
        return {
            "chief_complaint_summary": "Cold with headache and evening fever (3 days)",
            "clinical_analysis": (
                "**Chief complaints:** Coryza, headache, evening-predominant fever (3 days).\n\n"
                "**Modalities:** Chilly patient, thirstless, sore throat.\n\n"
                "**Working impression:** Acute febrile catarrh."
            ),
            "remedy_suggestions": (
                "- **Gelsemium 30C** — droopy, thirstless, aching, evening fever pattern.\n"
                "- **Bryonia 30C** — consider if thirst is present with worse-from-motion.\n"
                "- **Belladonna 200C** — if fever onset was sudden/high with throbbing headache."
            ),
            "rubrics": [
                {"rubric": "Fever, evening aggravation", "meaning": "Symptoms intensify in the evening hours"},
                {"rubric": "Thirstlessness during fever", "meaning": "No desire for water despite fever"},
            ],
            "miasm": "psoric",
            "ai_model": "mock-analyzer",
            "raw_response": {"mock": True},
        }

    data = _groq_json_completion(ANALYSIS_PROMPT.format(
        patient_name=patient_name, age=age or "unknown", gender=gender or "unknown",
        transcript=transcript_text,
    ), context="Analysis")
    data["ai_model"] = settings.groq_analysis_model
    data["raw_response"] = data.copy()
    return data


def _groq_json_completion(prompt: str, context: str) -> dict:
    try:
        from groq import Groq
    except ImportError as e:
        raise AiError("groq package not installed") from e

    client = Groq(api_key=settings.groq_api_key)
    try:
        resp = client.chat.completions.create(
            model=settings.groq_analysis_model,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.3,
        )
        return json.loads(resp.choices[0].message.content)
    except Exception as e:
        raise AiError(f"{context} failed: {e}") from e


# ---------------------------------------------------------------------------
# Pipeline B — telecall coaching (§3.9.3, §7). Deliberately a DIFFERENT prompt
# and output shape from the clinical ANALYSIS_PROMPT above: this is sales/
# communication coaching for the telecaller, not a medical case analysis.
# ---------------------------------------------------------------------------
CALL_ANALYSIS_PROMPT = """You are a telecalling communication coach for a homeopathy \
clinic's front-desk telecaller team. Read this transcript of a telecaller's phone call \
to a prospective patient (a "lead"). The call may contain Gujarati, Hindi, or English.

Your job is NOT clinical — do not diagnose or suggest remedies. Your job is to coach the \
telecaller on communication and conversion: what worked, what didn't, and what to do \
differently so more leads convert into patients who start treatment at the clinic.

Lead: {patient_name}, disease/interest: {disease}.
Call outcome logged by telecaller: {outcome}, onboarding decision: {onboarding_decision}.

Transcript:
{transcript}

Respond with ONLY a JSON object with these exact keys:
{{
  "scores": {{"opening": 1-10, "listening": 1-10, "empathy": 1-10, "objection_handling": 1-10, "closing": 1-10}},
  "good_moments": [{{"quote": "...", "why": "why this worked / patient tone changed here"}}],
  "game_changer_lines": [{{"quote": "...", "effect": "how this line moved the patient toward converting"}}],
  "mistakes": [{{"quote": "...", "what_went_wrong": "...", "better_line": "what to say instead"}}],
  "missed_opportunities": [{{"quote": "...", "what_was_missed": "..."}}],
  "conversion_prediction": "high | medium | low",
  "conversion_reason": "one short line explaining the prediction"
}}"""


def analyze_call(transcript_text: str, patient_name: str, disease: str,
                  outcome: str, onboarding_decision: str) -> dict:
    """Telecall coaching analysis. Returns scores/good_moments/game_changer_lines/
    mistakes/missed_opportunities/conversion_prediction/conversion_reason/ai_model."""
    if not ai_configured():
        return {
            "scores": {"opening": 7, "listening": 6, "empathy": 8, "objection_handling": 5, "closing": 6},
            "good_moments": [
                {"quote": "તમારી તકલીફ કેટલા દિવસથી છે?", "why": "Opened with empathy, let the patient explain first"},
            ],
            "game_changer_lines": [
                {"quote": "અમારા ડોક્ટર તમને પહેલી મુલાકાતમાં જ પ્લાન સમજાવશે",
                 "effect": "Reduced uncertainty about cost/commitment, patient tone warmed up"},
            ],
            "mistakes": [
                {"quote": "તમે ક્યારે આવી શકશો?", "what_went_wrong": "Asked for commitment before addressing price concern",
                 "better_line": "Address the cost question first, then offer specific time slots"},
            ],
            "missed_opportunities": [
                {"quote": "(silence after patient mentioned they'd tried other treatments)",
                 "what_was_missed": "Could have asked what didn't work before, to build trust"},
            ],
            "conversion_prediction": "medium",
            "conversion_reason": "Interested but price objection wasn't fully resolved",
            "ai_model": "mock-call-coach",
        }

    data = _groq_json_completion(CALL_ANALYSIS_PROMPT.format(
        patient_name=patient_name, disease=disease or "not specified",
        outcome=outcome, onboarding_decision=onboarding_decision or "not recorded",
        transcript=transcript_text,
    ), context="Call analysis")
    data["ai_model"] = settings.groq_analysis_model
    return data


# ---------------------------------------------------------------------------
# Report writing (§3.9.4). Reports are assembled from the *stored* call
# analyses — audio is never re-processed. Every report is a deterministic facts
# block (numbers the doctor can trust) followed by an AI-written coaching
# narrative; without an API key the narrative is derived from the same stored
# analyses instead, so the report is still real, just not prose-polished.
# ---------------------------------------------------------------------------
def _pct(n: int, d: int) -> str:
    return f"{round(n / d * 100, 1)}%" if d else "—"


def _scores_line(avg: dict) -> str:
    if not avg:
        return "_No scored calls in this period._"
    order = ["opening", "listening", "empathy", "objection_handling", "closing"]
    parts = [f"{k.replace('_', ' ').title()} **{avg[k]}**/10" for k in order if k in avg]
    return " · ".join(parts)


def _bullets(items: list, quote_key: str, why_key: str, limit: int = 5) -> str:
    if not items:
        return "_None recorded._"
    lines = []
    for it in items[:limit]:
        quote = (it.get(quote_key) or "").strip()
        why = (it.get(why_key) or "").strip()
        lead = it.get("lead")
        suffix = f" _(call with {lead})_" if lead else ""
        lines.append(f'- "{quote}" — {why}{suffix}')
    return "\n".join(lines)


def _daily_facts(d: dict) -> str:
    return (
        f"## Daily report — {d['period_start']:%d %b %Y}\n"
        f"**{d['telecaller_name']}**\n\n"
        f"| Metric | Value |\n|---|---|\n"
        f"| Calls assigned | {d['calls_assigned']} |\n"
        f"| Calls completed | {d['calls_completed']} |\n"
        f"| Calls logged | {d['calls_logged']} |\n"
        f"| Connected | {d['calls_connected']} "
        f"({_pct(d['calls_connected'], d['calls_logged'])} of logged) |\n"
        f"| Converted (onboarded) | {d['conversions']} |\n"
        f"| Conversion rate | {d['conversion_rate']}% of connected calls |\n"
        f"| Repeated mistakes | {d['repeated_mistake_count']} |\n\n"
        f"**Skill scores today:** {_scores_line(d['avg_scores'])}\n"
    )


def _weekly_facts(d: dict) -> str:
    rows = "\n".join(
        f"| {b['date']} | {b['calls']} | {b['connected']} | {b['conversions']} |"
        for b in d["by_day"]
    )
    converted = d["converted_patients"]
    if converted:
        conv_rows = "\n".join(
            f"| {p['name']} | {p['patient_code']} | {p['phone']} | "
            f"{p['disease'] or '—'} | {p['converted_on']} |"
            for p in converted
        )
        conv_table = (
            "| Patient | Code | Phone | Disease | Converted on |\n|---|---|---|---|---|\n"
            + conv_rows
        )
    else:
        conv_table = "_No leads converted to clinic patients this week._"
    return (
        f"## Weekly report — {d['period_start']:%d %b} to {d['period_end']:%d %b %Y}\n"
        f"**{d['telecaller_name']}**\n\n"
        f"| Metric | Value |\n|---|---|\n"
        f"| Calls assigned | {d['calls_assigned']} |\n"
        f"| Calls logged | {d['calls_logged']} |\n"
        f"| Connected | {d['calls_connected']} |\n"
        f"| Converted (onboarded) | {d['conversions']} |\n"
        f"| Conversion rate | {d['conversion_rate']}% of connected calls |\n"
        f"| Repeated mistakes | {d['repeated_mistake_count']} |\n\n"
        f"**Average skill scores:** {_scores_line(d['avg_scores'])}\n\n"
        f"### Day by day\n| Day | Calls | Connected | Converted |\n|---|---|---|---|\n{rows}\n\n"
        f"### Patients converted to the clinic this week\n{conv_table}\n"
    )


def _coaching_from_data(d: dict, *, weekly: bool) -> str:
    repeated = d["repeated_mistakes"]
    repeated_md = (
        "\n".join(f"- {r['label']} _(×{r['count']} — flagged before)_" for r in repeated)
        if repeated else "_Nothing repeated from earlier coaching — good sign._"
    )
    themes = d["mistake_themes"][:3]
    todo = (
        "\n".join(f"{i + 1}. {t['label']}" for i, t in enumerate(themes))
        if themes else "1. Keep doing what you did — no mistakes were flagged."
    )
    best = d.get("best_call")
    best_md = (
        f"Call with **{best['lead']}** — {_scores_line(best['scores'])}"
        if best else "_No scored calls._"
    )
    heading = "this week" if weekly else "today"
    return (
        f"### What went well {heading}\n{_bullets(d['good_moments'], 'quote', 'why')}\n\n"
        f"### Lines that moved the patient toward converting\n"
        f"{_bullets(d['game_changer_lines'], 'quote', 'effect')}\n\n"
        f"### Mistakes & missed opportunities\n"
        f"{_bullets(d['mistakes'], 'quote', 'what_went_wrong')}\n\n"
        f"### Repeated mistakes\n{repeated_md}\n\n"
        f"### What to improve{' next week' if weekly else ' tomorrow'}\n{todo}\n\n"
        f"### Best call {heading}\n{best_md}\n"
    )


REPORT_PROMPT = """You are a telecalling coach writing a {kind} report for a homeopathy \
clinic telecaller named {name}. Base it ONLY on the call-analysis data below — do not \
invent calls, quotes, or numbers.

Data (JSON):
{payload}

Write markdown with these sections, in this order, and nothing else:
### What went well
### Lines that moved the patient toward converting
### Mistakes & missed opportunities
### Repeated mistakes{repeat_hint}
### Top 3 things to improve {horizon}
### Best call

Quote the telecaller's actual words where the data provides them. Be specific and \
practical; write as if speaking directly to {name}. Keep it under 400 words."""


def _coaching_narrative(d: dict, *, weekly: bool) -> str:
    """AI-written coaching section, falling back to the data-derived version."""
    if not ai_configured():
        return _coaching_from_data(d, weekly=weekly)
    payload = json.dumps({
        "good_moments": d["good_moments"][:10],
        "game_changer_lines": d["game_changer_lines"][:10],
        "mistakes": d["mistakes"][:10],
        "repeated_mistakes": d["repeated_mistakes"],
        "avg_scores": d["avg_scores"],
        "conversions": d["conversions"],
        "calls_connected": d["calls_connected"],
        "best_call": d["best_call"],
    }, ensure_ascii=False)[:12000]
    prompt = REPORT_PROMPT.format(
        kind="weekly" if weekly else "daily", name=d["telecaller_name"], payload=payload,
        horizon="next week" if weekly else "tomorrow",
        repeat_hint=" (patterns already flagged in earlier reports)" if weekly else "",
    )
    try:
        from groq import Groq

        client = Groq(api_key=settings.groq_api_key)
        resp = client.chat.completions.create(
            model=settings.groq_analysis_model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.4,
        )
        return resp.choices[0].message.content.strip()
    except Exception:
        # A report that is a little plainer beats no report at 7 PM.
        return _coaching_from_data(d, weekly=weekly)


def write_daily_report(d: dict) -> str:
    return f"{_daily_facts(d)}\n{_coaching_narrative(d, weekly=False)}"


def write_weekly_report(d: dict) -> str:
    return f"{_weekly_facts(d)}\n{_coaching_narrative(d, weekly=True)}"


def write_digest(clinic_name: str, day, per_caller: list[dict], totals: dict) -> str:
    """Combined evening digest for the main doctor (§11.7)."""
    rows = "\n".join(
        f"| {d['telecaller_name']} | {d['calls_assigned']} | {d['calls_logged']} | "
        f"{d['calls_connected']} | {d['conversions']} | {d['conversion_rate']}% | "
        f"{d['repeated_mistake_count']} |"
        for d in sorted(per_caller, key=lambda x: -x["conversions"])
    )
    converted = totals["converted_patients"]
    if converted:
        conv = "\n".join(
            f"- **{p['name']}** ({p['patient_code']}, {p['phone']})"
            f"{' — ' + p['disease'] if p['disease'] else ''}"
            for p in converted
        )
    else:
        conv = "_No leads converted today._"

    attention = []
    for d in per_caller:
        if d["calls_connected"] >= 3 and d["conversion_rate"] == 0:
            attention.append(
                f"- **{d['telecaller_name']}** connected {d['calls_connected']} calls "
                f"with no conversions."
            )
        if d["repeated_mistake_count"] >= 3:
            attention.append(
                f"- **{d['telecaller_name']}** repeated {d['repeated_mistake_count']} "
                f"previously-flagged mistakes."
            )
    attention_md = "\n".join(attention) if attention else "_Nothing needs your attention today._"

    return (
        f"## Telecalling digest — {day:%d %b %Y}\n**{clinic_name}**\n\n"
        f"**{totals['conversions']} conversion(s)** from {totals['calls_connected']} "
        f"connected call(s) ({totals['conversion_rate']}%), "
        f"{totals['calls_logged']} call(s) logged against "
        f"{totals['calls_assigned']} assigned.\n\n"
        f"### By telecaller\n"
        f"| Telecaller | Assigned | Logged | Connected | Converted | Rate | Repeat mistakes |\n"
        f"|---|---|---|---|---|---|---|\n{rows}\n\n"
        f"### New patients onboarded today\n{conv}\n\n"
        f"### Needs your attention\n{attention_md}\n"
    )

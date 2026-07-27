# HomeoClinic AI — Functionality Reference

Short reference of everything the application does today. Spec sections in `REQUIREMENTS.md`.
Stack: React (Vite + TS) · FastAPI · SQLite/PostgreSQL · APScheduler · Groq (Gemini/Whisper-class) AI.

---

## 1. Roles & permissions

Five roles, per-clinic permission rows in `role_permissions` (editable by the main doctor, not hard-coded).
New permission keys are backfilled to existing clinics at startup.

| Permission key | Main | Senior | Assistant | Telecaller | Reception |
|---|---|---|---|---|---|
| `clinic.edit`, `staff.manage`, `settings.manage`, `audit.view` | ✅ | ❌ | ❌ | ❌ | ❌ |
| `patient.add` / `patient.edit` | ✅ | ✅ | ✅ | own leads | ✅ |
| `patient.delete` | ✅ | ❌ | ❌ | ❌ | ❌ |
| `patient.view_all` | ✅ | ✅ | ❌ | ❌ | ✅ (list only) |
| `call_list.create` | ✅ | ✅ | ❌ | ❌ | ✅ |
| `call.upload` (log calls, upload recordings) | ❌ | ❌ | ❌ | ✅ | ❌ |
| `telecall.view_all` (transcripts, analyses, all reports) | ✅ | ✅ | ❌ | own only | ❌ |
| `case.record` / `case.assess` | ✅ | ✅ | ✅ | ❌ | ❌ |
| `case.approve` | ✅ | ✅ | ❌ | ❌ | ❌ |
| `knowledge.manage` | ✅ | ✅ | ❌ | ❌ | ❌ |
| `billing.manage` | ✅ | ❌ | ❌ | ❌ | ✅ |

**Row-level scoping on top of permissions:** assistant doctors see only patients assigned to them;
telecallers see only leads assigned to them and only their own calls; receptionists never see
transcripts, call analyses, coaching reports, or recordings.

---

## 2. Auth & multi-clinic

| Feature | Detail |
|---|---|
| Clinic registration | Clinic + main doctor in one call → OTP → PIN → auto-login |
| Staff onboarding | Main doctor invites (role drop-down) → invite code + OTP → staff sets own PIN |
| Login | Phone + PIN, bcrypt-hashed, JWT access (15 min) + rotating refresh (30 days) |
| Lockout | 5 wrong PINs → 15-minute lock |
| **Multi-clinic** | Phone is unique **per clinic**. An ambiguous phone returns `409` with a clinic picker; `POST /v1/auth/clinics-for-phone` feeds the picker; `clinic_id` disambiguates login / PIN-set / invite-accept |
| Tenant isolation | Every table carries `clinic_id`; every query is scoped to the token's clinic. Cross-clinic reads return 404, cross-clinic assignment is silently skipped |

---

## 3. Patients & leads

One `patients` table for both — a lead is the same row with `patient_status='lead'`, so telecall
history stays attached forever.

- Fields: identity, contact, clinical (blood group, allergies, chronic, medications, family history), admin (referred by, ABHA, consent).
- Auto patient code per clinic (`SHC-P-000001`), duplicate-phone check (409), soft delete.
- **Patient type** drives the assignment form: `clinic` → *Assign Doctor*; `online` → *Assign Telecaller* (and auto-creates today's call assignment).
- Status lifecycle: `lead → onboarded → active` / `not_interested`.
- Search by name / phone / code; disease master drop-down (20 seeded, Gujarati labels, clinic-extendable).
- Patient list filters by status (All / Active / Leads / Onboarded / Not interested) and shows the match count.
- **Export CSV** downloads the currently filtered list (UTF-8 BOM so Excel renders Gujarati names).
- **Timeline** merges consultations and telecalls, newest first; receptionists see cases only.

---

## 4. Module A — AI case-taking

| Step | What happens |
|---|---|
| New case | Draft created against a patient |
| Record / upload | Audio or video, stored per clinic under `media/<clinic_id>/<case_id>/` |
| AI transcript | Gujarati/Hindi/English auto-detected, speaker labels, stored as version 0 |
| AI analysis | Chief complaint, clinical analysis, remedy suggestions, rubrics, miasm |
| Assessment | Assistant's comment + structured prescription (remedy, potency, dose form, quantity, frequency, duration, instructions) |
| Submit | → main doctor's queue, doctor notified |
| Review | Approve (case number `SHC-C-2026-00001`, Rx marked approved, assistant notified, **prescription PDF generated**) or Return with feedback |
| Reprocess | Re-runs AI on the latest recording after a failure |

States: `draft → processing → ai_ready → in_assessment → submitted → returned → finalized` (+ `failed`).
Without `GROQ_API_KEY` the AI layer returns clearly-labelled mock output so the whole flow runs offline.

**Prescription PDF** — On case approval, a print-ready prescription PDF is generated locally using ReportLab. It is saved in the case's media directory (`media/<clinic_id>/<case_id>/prescription.pdf`), its path is stored in `cases.pdf_url`, and it can be downloaded via `/v1/cases/{case_id}/prescription.pdf`. It includes support for Noto Sans Gujarati/Devanagari Unicode fonts with Helvetica fallback.

---

## 5. Module B — Telecalling

**Receptionist** — adds leads; bulk-assigns them to a telecaller for a date; reassigns, moves dates, cancels.

**Telecaller** — Today's Calls (pending first) → lead page: tap-to-dial, inline-edit blank address/disease,
call history, outcome (`connected / no_answer / busy / wrong_number / call_later`), onboarding decision
(`yes / no / follow_up`) with a free-text note, optional reschedule date, recording upload.
`called_at` can be back-dated for calls logged at end of shift.

**On `onboarding=yes`** — the lead flips to `onboarded` in the same transaction and reception is notified to book the first consultation.

**Per-recording AI coaching** — transcript + call analysis: 5 skill scores (opening, listening, empathy,
objection handling, closing), good moments, game-changer lines, mistakes with better lines,
missed opportunities, conversion prediction. Visible to the telecaller immediately.

---

## 6. Reports & growth

All reports are written from **stored call analyses** — audio is never reprocessed. Each report is a
deterministic facts table plus an AI coaching narrative (with a data-derived fallback if the LLM is down).
Idempotent: re-running a period refreshes rather than duplicates.

| Report | Schedule | Contents |
|---|---|---|
| **Daily** (per telecaller) | Mon–Sat 19:00 IST | Assigned/completed/logged/connected/converted, conversion rate, skill scores, what went well, game-changer lines, mistakes, repeated mistakes, what to improve tomorrow, best call |
| **Weekly** (per telecaller) | Sat 17:00 IST | The above for Mon–Sat, day-by-day table, **table of patients converted to the clinic this week** (name, code, phone, disease, date), repeated mistakes vs the previous 4 weeks |
| **Evening digest** (main + senior doctor) | Mon–Sat 19:00 IST | Every telecaller side by side, clinic totals, new patients onboarded today, "needs your attention" flags |

**Repeated-mistake detection** clusters coaching notes into themes by shared rare words and counts how
many repeat a theme already flagged — this is the feedback-adoption number.

**My Growth (telecaller)** — conversion-ratio line with weekly reports marked on the axis, feedback-adoption
line (repeated mistakes trending down = improving), calls/day bars, skill-score meters.

**Telecaller Overview (doctor)** — 12-week clinic lead→patient conversion chart, weekly conversion-rate line,
all telecallers side by side with trend (improving/declining/steady), drill-down into any telecaller's
reports and conversion history, and a manual "Run today's reports / Run weekly report" button.

---

## 7. Scheduled jobs (Asia/Kolkata)

| Job | Schedule |
|---|---|
| Daily telecaller reports + digest | Mon–Sat 19:00 |
| Weekly telecaller reports | Sat 17:00 |
| Reschedule roll-forward | daily 00:05 |
| Stuck-recording retry (>30 min) | every 15 min |

Sundays skipped. Runs missed while the server was down are replayed at startup (every job is idempotent).
`GET /health` reports each job's next fire time. A main doctor can trigger any job on demand via
`POST /v1/reports/run?job=daily|weekly|rollforward|stuck`.

---

## 8. Cross-cutting

- **Notifications** — in-app bell: case submitted / approved / returned, lead onboarded, daily & weekly report ready, evening digest. Read / read-all / unread-count.
- **Profile** — edit details, change PIN, upload/remove photo.
- **AI Settings & prompt-template editor** — Main doctor only (`settings.manage` permission). Manage clinic profile, AI configuration (output language, max regenerations, RAG settings, model tier, monthly token budget), and default/active prompt templates.
- **Audit trail viewer** — Read-only, clinic-scoped audit trail (viewable via `GET /v1/audit` for users with `audit.view` permission). Actions like `CREATE` and `UPDATE` are logged automatically with snapshots and diffs.
- **Role-aware navigation** — each role only sees the screens it can use.
- **Offline-tolerant AI** — no API key → labelled mock output, so every flow is demoable and testable.

---

## 9. API surface

`/v1/auth/*` register-clinic · clinics-for-phone · otp/send · otp/verify · pin/set · login · refresh
`/v1/staff*` list · invite · accept-invite · update · `/v1/roles/permissions` (get/put)
`/v1/patients*` CRUD · search · `/calls` · `/cases` · `/timeline` · `/v1/diseases`
`/v1/cases/*` queue · get · media (+file) · reprocess · assessment · submit · approve · return · `{case_id}/prescription.pdf` (download PDF)
`/v1/call-assignments` create/list/patch · `/v1/my/calls` · `/v1/leads/{id}` · `/v1/calls` (+recording, +file)
`/v1/my/reports` · `/v1/my/reports/{id}` · `/v1/my/metrics` · `/v1/reports/digests` · `/v1/reports/run`
`/v1/telecallers/overview` · `/v1/telecallers/{id}/reports` · `/v1/telecallers/{id}/metrics` · `/v1/clinic/conversion-chart`
`/v1/analytics/*` funnel · lead-sources · drop-reasons · remedy-outcomes
`/v1/ai/*` settings (get/put) · prompt-templates (CRUD/toggle)
`/v1/clinic` (get/put clinic profile)
`/v1/audit` (get audit logs)
`/v1/remedies` (get remedies list)
`/v1/notifications*` · `/v1/me*` · `/health`

---

## 10. Testing & demo data

`cd backend && python -m pytest` — 11 tests, no network calls.

- `test_multiclinic.py` — two clinics with deliberately colliding phone numbers prove tenant isolation.
- `test_telecalling_reports.py` — full funnel with 4 users (doctor, receptionist, 2 telecallers): lead → assignment → call → recording → AI analysis → onboarded → daily + weekly reports + digest, plus per-role access assertions and job idempotency.
- `test_smoke.py` — auth, patients, staff invite, assignment visibility.

`python -m scripts.seed_demo` — two clinics, full staff rosters, three weeks of telecalls with coaching
analyses and generated reports. Prints all logins (PIN `1234`). Refuses to run over an existing database.

---

## 11. Not yet implemented

knowledge-base RAG with citations (§7.1A) · analysis refine-and-regenerate loop (§7.1C) · WhatsApp sharing (prescription PDF is generated but not automatically shared) · appointments & queue · billing · Alembic migrations (currently `create_all` + an additive dev auto-migrate).

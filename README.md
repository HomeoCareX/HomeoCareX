# HomeoClinic AI (HomeoCareX)

Clinic & case-management system for homeopathy clinics with AI-assisted Gujarati
case-taking.

The product spec (`REQUIREMENTS.md`) is kept outside this repo; section references
throughout the code and docs (§3.9, §5.21, …) point at it. See
[`FUNCTIONALITY.md`](FUNCTIONALITY.md) for a short reference of everything the app
currently does.

**Stack:** React (Vite + TS) web portal · FastAPI (Python) backend · PostgreSQL
(SQLite for zero-setup local dev).

## What's built so far (Slice 1 — Foundation, Auth & Patients)

- Clinic + main-doctor registration → OTP → PIN → auto-login
- Phone-OTP / PIN auth with bcrypt-hashed PINs, JWT access + rotating refresh tokens,
  5-attempt lockout
- Per-clinic role-permission matrix (main/senior/assistant doctor, telecaller,
  receptionist), seeded from the §2 matrix and editable
- Staff invite → accept flow
- Patient / lead registry with duplicate-phone check, auto patient codes
  (`AHC-P-000001`), search, disease master drop-down
- React portal: Register, Login, Dashboard, Patients (+ add), Patient detail, Staff

### Module A — AI case-taking
- Record/upload a consultation → Gujarati transcript → structured clinical analysis
  with rubrics, remedy suggestions and miasm
- Assistant assessment + structured prescription → submit → main-doctor review →
  approve (case number, `SHC-C-2026-00001`) or return with feedback
- Patient timeline merging consultations and telecalls

### Module B — Telecalling & coaching (§3.9)
- Receptionist call-list builder; bulk assign leads to telecallers for a date
- Telecaller Today's Calls → lead page → outcome + onboarding decision →
  `onboarding=yes` promotes the lead to a clinic patient and notifies reception
- Call recording upload → transcript → **call-analysis** (5 skill scores, good
  moments, game-changer lines, mistakes, missed opportunities, conversion prediction)
- **Daily report** per telecaller (Mon–Sat 19:00 IST) and **weekly report**
  (Sat 17:00 IST), written from the stored call analyses — audio is never
  re-processed. The weekly report includes the table of patients converted to the
  clinic that week, plus repeated-mistake detection against the previous 4 weeks.
- **Evening digest for the main/senior doctor** — every telecaller's numbers in one
  message, plus who was onboarded today and who needs attention
- **My Growth** dashboard: conversion-ratio line (weekly reports marked on the
  axis), feedback-adoption line (repeated mistakes trending down), calls/day,
  skill-score meters
- **Telecaller Overview** for the doctor: side-by-side comparison with trend, the
  clinic's 12-week lead→patient conversion chart, and drill-down into any
  telecaller's reports

### Multi-tenancy
Every table carries `clinic_id` and every query is scoped to the token's clinic.
Phone numbers are unique **per clinic**, so one person can hold accounts in several
clinics: login returns `409` with a clinic picker when a number is ambiguous, and
`POST /v1/auth/clinics-for-phone` feeds that picker. `tests/test_multiclinic.py`
runs two clinics with deliberately colliding phone numbers to prove the isolation.

### Scheduled jobs
`app/scheduler.py` runs APScheduler in Asia/Kolkata: daily reports Mon–Sat 19:00,
weekly Sat 17:00, reschedule roll-forward 00:05, stuck-recording retry every 15 min.
Sundays are skipped. Runs missed while the server was down are replayed at startup
(every job is idempotent). `GET /health` reports the next fire time of each job, and
a main doctor can trigger any job on demand from **Telecallers → Run today's reports**
or `POST /v1/reports/run?job=daily|weekly|rollforward|stuck`.

## Getting Started & Run Options

You can run the application either using **Docker Compose** (recommended for a quick, zero-dependency setup) or **manually**.

### Option A: Running with Docker Compose (Recommended)

This compiles the FastAPI backend and the React Vite frontend in separate containers, configures networking, and mounts persistent volumes for the database and uploads.

1. Ensure **Docker Desktop** is running on your machine.
2. In the project root, start the containers:
   ```bash
   docker-compose up --build
   ```
3. Access the application:
   * **Web Portal (Frontend)**: [http://localhost:5173](http://localhost:5173)
   * **API Docs (Backend)**: [http://localhost:8010/docs](http://localhost:8010/docs)
   * **API Health Check**: [http://localhost:8010/health](http://localhost:8010/health)

*Note: Database files are persisted in a Docker volume `sqlite-data` and media uploads are kept in `media-data` so they aren't lost when containers rebuild.*

---

### Option B: Manual Local Setup

#### 1. Backend (http://localhost:8010):
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env
uvicorn app.main:app --port 8010 --reload
```

* **API Docs**: [http://localhost:8010/docs](http://localhost:8010/docs).
* **Dev Mode OTP/Invites**: In development, OTP and invite codes are returned directly in API responses and printed to the server logs (no SMS provider needed).
* **Offline AI Mode**: If `GROQ_API_KEY` is not set in `.env`, the system runs in mock mode with realistic pre-configured AI responses.

#### 2. Seed Demo Data
To populate the database with two clinics, full staff rosters, three weeks of telecalls, coaching analyses, and reports:
```bash
cd backend
source .venv/bin/activate
python -m scripts.seed_demo
```
*(Prints all login credentials; all use PIN `1234`).*

#### 3. Frontend (http://localhost:5173):
```bash
cd frontend
npm install
npm run dev
```
The Vite dev server proxies `/v1` and `/health` to the backend on `http://localhost:8010`.

---

### Running Automated Tests
The backend contains unit and integration tests running against an isolated SQLite database without making external network calls.
```bash
cd backend
source .venv/bin/activate
python -m pytest -q
```

---

## Switching to PostgreSQL

Set `DATABASE_URL=postgresql+psycopg2://user:pass@host:5432/homeoclinic` in `backend/.env`. The models use a portable UUID type (native `UUID` on Postgres, `CHAR(36)` on SQLite), so no schema changes are needed. For production, replace `Base.metadata.create_all` with Alembic migrations and add pgvector for the knowledge-base embeddings (§5.16).


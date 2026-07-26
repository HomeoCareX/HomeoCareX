"""Server-side cron for the jobs in §6.1, all in Asia/Kolkata.

| Job                      | Schedule       |
|--------------------------|----------------|
| Daily telecaller reports | Mon–Sat 19:00  |
| Weekly telecaller report | Sat 17:00      |
| Reschedule roll-forward  | daily 00:05    |
| Stuck-processing retry   | every 15 min   |

Every job is idempotent (UNIQUE keys on the report/assignment rows), so a run
the server slept through is simply replayed at startup — see `catch_up`.
"""
from __future__ import annotations

import logging

from .config import settings
from .database import SessionLocal
from .reporting import (
    IST,
    ist_now,
    is_working_day,
    run_daily_job,
    run_rollforward_job,
    run_stuck_processing_job,
    run_weekly_job,
)

log = logging.getLogger("homeoclinic.scheduler")

_scheduler = None


def _run(name: str, fn, *args, **kwargs) -> None:
    """Run a job on its own session; a failure must never kill the scheduler."""
    db = SessionLocal()
    try:
        result = fn(db, *args, **kwargs)
        log.info("job %s finished: %s", name, result)
    except Exception:
        log.exception("job %s failed", name)
        db.rollback()
    finally:
        db.close()


def job_daily_reports() -> None:
    _run("daily_reports", run_daily_job)


def job_weekly_reports() -> None:
    _run("weekly_reports", run_weekly_job)


def job_rollforward() -> None:
    _run("rollforward", run_rollforward_job)


def job_stuck_processing() -> None:
    _run("stuck_processing", run_stuck_processing_job)


def catch_up() -> None:
    """Replay today's already-due runs after a restart (§6.1, missed runs).

    Safe to call unconditionally: the report jobs upsert by (telecaller, type,
    period) and roll-forward skips assignments that already exist.
    """
    now = ist_now()
    today = now.date()
    if not is_working_day(today):
        return
    job_rollforward()
    if now.hour >= 17 and today.weekday() == 5:
        job_weekly_reports()
    if now.hour >= 19:
        job_daily_reports()


def start_scheduler() -> None:
    """Start the cron. No-op if APScheduler isn't installed or is disabled."""
    global _scheduler
    if not settings.scheduler_enabled or _scheduler is not None:
        return
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
    except ImportError:
        log.warning("APScheduler not installed — scheduled reports are OFF. "
                    "Main doctors can still run them from Reports → Run now.")
        return

    _scheduler = BackgroundScheduler(timezone=IST)
    # mon-sat: the clinic is closed on Sunday, so no daily report is produced.
    _scheduler.add_job(job_daily_reports, "cron", day_of_week="mon-sat", hour=19, minute=0,
                       id="daily_reports", replace_existing=True)
    _scheduler.add_job(job_weekly_reports, "cron", day_of_week="sat", hour=17, minute=0,
                       id="weekly_reports", replace_existing=True)
    _scheduler.add_job(job_rollforward, "cron", hour=0, minute=5,
                       id="rollforward", replace_existing=True)
    _scheduler.add_job(job_stuck_processing, "interval", minutes=15,
                       id="stuck_processing", replace_existing=True)
    _scheduler.start()
    log.info("scheduler started (Asia/Kolkata)")

    catch_up()


def scheduler_status() -> dict:
    """Surfaced on /health so ops can see the cron really is armed."""
    if _scheduler is None:
        return {"running": False, "jobs": []}
    return {
        "running": True,
        "timezone": "Asia/Kolkata",
        "jobs": [
            {"id": j.id,
             "next_run": j.next_run_time.isoformat() if j.next_run_time else None}
            for j in _scheduler.get_jobs()
        ],
    }


def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None

"""APScheduler bootstrap.

Two cron jobs in Asia/Singapore:
  • morning_check at 05:00 — only fires if today is a training day in the
    active plan.
  • auto_pause_check at 23:30.

Idempotent start/stop. Safe to import in tests.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select

from .config import SG_TZ, today_sgt

log = logging.getLogger(__name__)
_scheduler: BackgroundScheduler | None = None


_DOW_MAP = {0: "MO", 1: "TU", 2: "WE", 3: "TH", 4: "FR", 5: "SA", 6: "SU"}


def _is_training_day_today() -> bool:
    """Return True if today's ISO weekday is in the active goal's
    ``training_days_iso`` list."""
    from .db.models import Goal
    from .db.session import session_scope

    today_dow = _DOW_MAP[today_sgt().weekday()]
    with session_scope() as s:
        g = s.execute(
            select(Goal).where(Goal.status == "active").order_by(Goal.created_at.desc()).limit(1)
        ).scalar_one_or_none()
        if g is None:
            return False
        days = {d.strip() for d in g.training_days_iso.split(",")}
        return today_dow in days


def _morning_check_job() -> None:
    if not _is_training_day_today():
        log.info("morning_check skipped: %s not a training day", today_sgt())
        return
    from .coach import triggers

    try:
        triggers.morning_check()
    except Exception:
        log.exception("morning_check failed")


def _auto_pause_check_job() -> None:
    from .coach.auto_pause import run_auto_pause_check

    try:
        result = run_auto_pause_check()
        log.info("auto_pause_check: %s", result)
    except Exception:
        log.exception("auto_pause_check failed")


def start_scheduler() -> BackgroundScheduler:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        return _scheduler

    sched = BackgroundScheduler(timezone=SG_TZ)
    sched.add_job(
        _morning_check_job,
        CronTrigger(hour=5, minute=0, timezone=SG_TZ),
        id="morning_check",
        replace_existing=True,
    )
    sched.add_job(
        _auto_pause_check_job,
        CronTrigger(hour=23, minute=30, timezone=SG_TZ),
        id="auto_pause_check",
        replace_existing=True,
    )
    sched.start()
    _scheduler = sched
    log.info("scheduler started: morning_check@05:00 SGT, auto_pause_check@23:30 SGT")
    return sched


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
    _scheduler = None

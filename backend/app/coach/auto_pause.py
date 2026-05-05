"""Auto-pause-on-skip detection.

For each scheduled session whose date has passed (and which still has
``status='scheduled'``), find a matching ``garmin_activities`` row within
tolerance:

* activity type ∈ {running, treadmill_running, trail_running}
* distance within ±AUTO_PAUSE_DISTANCE_TOLERANCE_PCT  OR
* duration within ±AUTO_PAUSE_DURATION_TOLERANCE_MIN

A session that has a matching activity is marked ``completed`` and linked.

A session that lacks one is marked ``skipped`` (a soft warning surfaced in
the UI). If ``AUTO_PAUSE_CONSECUTIVE_MISSES`` consecutive skipped sessions
accumulate, fire the ``auto_pause`` trigger.

Called by:
  • the scheduler at 23:30 SGT daily
  • the manual ``POST /triggers/auto_pause_check`` endpoint
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select

from ..config import settings, today_sgt
from ..db.models import GarminActivity, TrainingPlanVersion, TrainingSession
from ..db.session import session_scope


def _matches(planned: TrainingSession, actual: GarminActivity, cfg) -> bool:
    if actual.activity_type_normalized not in {"running", "treadmill_running", "trail_running"}:
        return False
    p_d = planned.total_distance_km or 0.0
    a_d = (actual.distance_m or 0.0) / 1000.0
    if p_d > 0:
        dist_ok = abs(a_d - p_d) / p_d * 100 <= cfg.auto_pause_distance_tolerance_pct
    else:
        dist_ok = False
    p_s = planned.total_duration_s_est or 0.0
    a_s = actual.duration_s or 0.0
    if p_s > 0:
        dur_ok = abs(a_s - p_s) / 60.0 <= cfg.auto_pause_duration_tolerance_min
    else:
        dur_ok = False
    return dist_ok or dur_ok


def find_match_for(s, planned: TrainingSession) -> GarminActivity | None:
    cfg = settings()
    day = planned.date
    start = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc)
    end = datetime.combine(day, datetime.max.time(), tzinfo=timezone.utc)
    candidates = s.execute(
        select(GarminActivity)
        .where(GarminActivity.start_time_utc >= start)
        .where(GarminActivity.start_time_utc <= end)
        .order_by(GarminActivity.start_time_utc)
    ).scalars().all()
    for a in candidates:
        if _matches(planned, a, cfg):
            return a
    return None


def run_auto_pause_check() -> dict[str, Any]:
    """Walk past scheduled sessions, mark matches as completed and misses as
    skipped, and fire the auto_pause trigger if N consecutive misses accumulate.

    Two phases by design — phase 1 commits the classification, phase 2 fires
    the trigger if needed. Splitting them avoids holding a SQLite transaction
    open across the subprocess spawn (which writes to the same DB via the MCP
    and would deadlock).
    """
    cfg = settings()
    today = today_sgt()
    consecutive_threshold = cfg.auto_pause_consecutive_misses

    # --- Phase 1: classify past scheduled sessions
    matched_ids: list[int] = []
    skipped_ids: list[int] = []
    run_skipped_in_order: list[int] = []
    has_active_plan = True

    with session_scope() as s:
        active_pv = s.execute(
            select(TrainingPlanVersion)
            .where(TrainingPlanVersion.is_active.is_(True))
            .order_by(TrainingPlanVersion.generated_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        if active_pv is None:
            return {"matched": 0, "skipped": 0, "auto_pause_fired": False}

        past = s.execute(
            select(TrainingSession)
            .where(TrainingSession.plan_version_id == active_pv.id)
            .where(TrainingSession.date < today)
            .where(TrainingSession.status == "scheduled")
            .order_by(TrainingSession.date)
        ).scalars().all()

        for ts in past:
            if ts.workout_type == "rest":
                ts.status = "completed"
                continue
            match = find_match_for(s, ts)
            if match is not None:
                ts.status = "completed"
                ts.completed_activity_id = match.id
                matched_ids.append(ts.id)
            else:
                ts.status = "skipped"
                skipped_ids.append(ts.id)

        all_sessions = s.execute(
            select(TrainingSession)
            .where(TrainingSession.plan_version_id == active_pv.id)
            .where(TrainingSession.workout_type != "rest")
            .where(TrainingSession.date <= today)
            .order_by(TrainingSession.date)
        ).scalars().all()

        run_skipped_reverse: list[int] = []
        for ts in reversed(all_sessions):
            if ts.status == "skipped":
                run_skipped_reverse.append(ts.id)
            elif ts.status == "completed":
                break
            else:
                continue
        run_skipped_in_order = list(reversed(run_skipped_reverse))

    # --- Phase 2: fire the trigger (outside the phase-1 transaction)
    fired_auto_pause = False
    plan_event_id: int | None = None
    if len(run_skipped_in_order) >= consecutive_threshold and has_active_plan:
        from . import triggers

        inv = triggers.auto_pause(missed_session_ids=run_skipped_in_order)
        fired_auto_pause = True
        plan_event_id = inv.plan_event_id

    return {
        "matched": len(matched_ids),
        "skipped": len(skipped_ids),
        "auto_pause_fired": fired_auto_pause,
        "plan_event_id": plan_event_id,
        "consecutive_misses_threshold": consecutive_threshold,
    }

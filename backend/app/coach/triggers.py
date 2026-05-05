"""High-level trigger entry points.

Each trigger:
  1. Persists a ``plan_events`` row (handled inside ``runner.invoke``).
  2. Builds the trigger-specific prompt context.
  3. Calls ``runner.invoke``.
  4. Returns a ``CoachInvocation``.
"""

from __future__ import annotations

from datetime import date as Date
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select

from ..config import today_sgt
from ..db.models import (
    GarminActivity,
    Goal,
    TrainingPlanVersion,
    TrainingSession,
)
from ..db.session import session_scope
from ..schemas.coach_response import CoachResponse
from . import runner
from .prompts import PromptContext, goal_summary


def _serialize_goal(g: Goal) -> dict[str, Any]:
    return {
        "id": g.id,
        "type": g.type,
        "target_distance_m": g.target_distance_m,
        "target_time_s": g.target_time_s,
        "race_date": g.race_date.isoformat() if g.race_date else None,
        "frequency_per_week": g.frequency_per_week,
        "training_days_iso": g.training_days_iso,
        "weeks_total": g.weeks_total,
        "status": g.status,
    }


def _active_goal(s) -> Goal | None:
    return s.execute(
        select(Goal).where(Goal.status == "active").order_by(Goal.created_at.desc()).limit(1)
    ).scalar_one_or_none()


def _today_session(s, plan_version_id: int, day: Date) -> TrainingSession | None:
    return s.execute(
        select(TrainingSession)
        .where(TrainingSession.plan_version_id == plan_version_id)
        .where(TrainingSession.date == day)
    ).scalar_one_or_none()


def initial_plan(goal_id: int) -> runner.CoachInvocation:
    with session_scope() as s:
        goal = s.get(Goal, goal_id)
        if goal is None:
            raise ValueError(f"goal {goal_id} not found")
        gd = _serialize_goal(goal)

    ctx = PromptContext(
        trigger="initial_plan",
        goal_summary=goal_summary(gd),
        today_local=today_sgt().isoformat(),
    )
    return runner.invoke(
        trigger="initial_plan",
        ctx=ctx,
        goal_id=goal_id,
        goal=gd,
        plan_event_payload={"goal_id": goal_id},
    )


def morning_check() -> runner.CoachInvocation:
    today = today_sgt()
    yest = today - timedelta(days=1)

    with session_scope() as s:
        goal = _active_goal(s)
        if goal is None:
            raise RuntimeError("no active goal; cannot run morning_check")
        gd = _serialize_goal(goal)
        active_pv = s.execute(
            select(TrainingPlanVersion)
            .where(TrainingPlanVersion.goal_id == goal.id)
            .where(TrainingPlanVersion.is_active.is_(True))
            .limit(1)
        ).scalar_one_or_none()

        today_sess = _today_session(s, active_pv.id, today) if active_pv else None
        yest_sess = _today_session(s, active_pv.id, yest) if active_pv else None
        # Match yesterday's planned session against actual Garmin activities
        yest_actual = None
        if yest_sess is not None:
            yest_actual = s.execute(
                select(GarminActivity)
                .where(GarminActivity.activity_type_normalized.in_(["running", "treadmill_running", "trail_running"]))
                .where(GarminActivity.start_time_utc >= datetime.combine(yest, datetime.min.time(), tzinfo=timezone.utc))
                .where(GarminActivity.start_time_utc < datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc))
                .order_by(GarminActivity.start_time_utc)
                .limit(1)
            ).scalar_one_or_none()

    ctx = PromptContext(
        trigger="morning_check",
        goal_summary=goal_summary(gd),
        today_local=today.isoformat(),
        today_dow=["MO", "TU", "WE", "TH", "FR", "SA", "SU"][today.weekday()],
        today_session_summary=_summarize_session(today_sess),
        yesterday_session_summary=_summarize_session(yest_sess),
        yesterday_actual_summary=_summarize_activity(yest_actual),
    )
    return runner.invoke(
        trigger="morning_check",
        ctx=ctx,
        goal_id=goal.id,
        goal=gd,
        plan_event_payload={"goal_id": goal.id, "for_date": today.isoformat()},
    )


def reschedule(session_id: int, new_date: Date) -> runner.CoachInvocation:
    with session_scope() as s:
        sess = s.get(TrainingSession, session_id)
        if sess is None:
            raise ValueError(f"training_session {session_id} not found")
        old_date = sess.date
        pv = s.get(TrainingPlanVersion, sess.plan_version_id)
        goal = s.get(Goal, pv.goal_id)
        gd = _serialize_goal(goal)
        moved_summary = _summarize_session(sess)

    ctx = PromptContext(
        trigger="reschedule",
        goal_summary=goal_summary(gd),
        today_local=today_sgt().isoformat(),
        moved_session_summary=moved_summary,
        old_date=old_date.isoformat(),
        new_date=new_date.isoformat(),
    )
    return runner.invoke(
        trigger="reschedule",
        ctx=ctx,
        goal_id=goal.id,
        goal=gd,
        plan_event_payload={
            "goal_id": goal.id,
            "session_id": session_id,
            "old_date": old_date.isoformat(),
            "new_date": new_date.isoformat(),
        },
    )


def pause(reason: str | None = None) -> runner.CoachInvocation:
    with session_scope() as s:
        goal = _active_goal(s)
        if goal is None:
            raise RuntimeError("no active goal; nothing to pause")
        gd = _serialize_goal(goal)
        # Mark goal paused
        goal.status = "paused"

    ctx = PromptContext(
        trigger="pause",
        goal_summary=goal_summary(gd),
        today_local=today_sgt().isoformat(),
        pause_reason=reason or "—",
    )
    return runner.invoke(
        trigger="pause",
        ctx=ctx,
        goal_id=goal.id,
        goal=gd,
        plan_event_payload={"goal_id": goal.id, "reason": reason},
    )


def resume(reason: str | None = None) -> runner.CoachInvocation:
    with session_scope() as s:
        goal = s.execute(
            select(Goal).where(Goal.status == "paused").order_by(Goal.created_at.desc()).limit(1)
        ).scalar_one_or_none()
        if goal is None:
            raise RuntimeError("no paused goal to resume")
        gd = _serialize_goal(goal)
        # Mark goal active again
        goal.status = "active"
        paused_at = goal.created_at  # placeholder; ideally tracked on plan_events

    ctx = PromptContext(
        trigger="resume",
        goal_summary=goal_summary(gd),
        today_local=today_sgt().isoformat(),
        paused_at=paused_at.isoformat() if paused_at else "—",
        pause_reason=reason or "—",
    )
    return runner.invoke(
        trigger="resume",
        ctx=ctx,
        goal_id=goal.id,
        goal=gd,
        plan_event_payload={"goal_id": goal.id, "reason": reason},
    )


def auto_pause(missed_session_ids: list[int]) -> runner.CoachInvocation:
    with session_scope() as s:
        goal = _active_goal(s)
        if goal is None:
            raise RuntimeError("no active goal; nothing to auto-pause")
        gd = _serialize_goal(goal)
        # Mark goal paused
        goal.status = "paused"
        missed = [s.get(TrainingSession, sid) for sid in missed_session_ids]
        missed_summaries = "\n".join(
            f"- {x.date.isoformat()} {x.workout_type} ({x.total_distance_km or 0:.1f} km)"
            for x in missed
            if x is not None
        )

    ctx = PromptContext(
        trigger="auto_pause",
        goal_summary=goal_summary(gd),
        today_local=today_sgt().isoformat(),
        missed_sessions=missed_summaries or "(none)",
    )
    return runner.invoke(
        trigger="auto_pause",
        ctx=ctx,
        goal_id=goal.id,
        goal=gd,
        plan_event_payload={"goal_id": goal.id, "missed_session_ids": missed_session_ids},
    )


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------


def _summarize_session(s: TrainingSession | None) -> str:
    if s is None:
        return "—"
    parts = [s.workout_type]
    if s.total_distance_km:
        parts.append(f"{s.total_distance_km:.1f} km")
    if s.total_duration_s_est:
        parts.append(f"{int(s.total_duration_s_est/60)} min est.")
    return " · ".join(parts)


def _summarize_activity(a: GarminActivity | None) -> str:
    if a is None:
        return "—"
    parts = [a.activity_type_normalized]
    if a.distance_m:
        parts.append(f"{a.distance_m/1000:.2f} km")
    if a.duration_s:
        parts.append(f"{int(a.duration_s/60)} min")
    if a.avg_hr:
        parts.append(f"avg HR {int(a.avg_hr)} bpm")
    return " · ".join(parts)

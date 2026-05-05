"""Tiny read-only MCP server exposing the local SQLite over stdio.

The Claude Code subprocess loads this via ``--mcp-config`` and uses it for ALL
historical reads. The Garmin MCP is reserved for live overnight data only.

All tools are pure reads over the local DB. They cannot mutate state.

Tools:
    db_query_activities_window(start, end, limit=500)
    db_query_daily_window(start, end)
    db_query_user_zones()
    db_query_prior_plan()
"""

from __future__ import annotations

import json
from datetime import date as Date
from typing import Any

from mcp.server.fastmcp import FastMCP
from sqlalchemy import desc, select

from ..db.models import (
    GarminActivity,
    GarminDaily,
    GarminUserMetric,
    Goal,
    TrainingPlanVersion,
    TrainingSession,
)
from ..db.session import session_scope

mcp = FastMCP("rondb")


def _activity_row(a: GarminActivity) -> dict[str, Any]:
    return {
        "id": a.id,
        "activity_id": a.activity_id,
        "type": a.type,
        "activity_type_normalized": a.activity_type_normalized,
        "start_time_utc": a.start_time_utc.isoformat() if a.start_time_utc else None,
        "start_time_local": a.start_time_local.isoformat() if a.start_time_local else None,
        "distance_m": a.distance_m,
        "duration_s": a.duration_s,
        "avg_hr": a.avg_hr,
        "max_hr": a.max_hr,
        "avg_pace_s_per_km": a.avg_pace_s_per_km,
        "elevation_gain_m": a.elevation_gain_m,
        "training_load": a.training_load,
    }


def _daily_row(d: GarminDaily) -> dict[str, Any]:
    return {
        "date": d.date.isoformat(),
        "resting_hr": d.resting_hr,
        "hrv_overnight": d.hrv_overnight,
        "sleep_score": d.sleep_score,
        "sleep_duration_s": d.sleep_duration_s,
        "body_battery_max": d.body_battery_max,
        "body_battery_min": d.body_battery_min,
        "stress_avg": d.stress_avg,
    }


@mcp.tool()
def db_query_activities_window(start: str, end: str, limit: int = 500) -> str:
    """Return running-activity rows in [start, end] inclusive.

    Args:
        start: ISO date (YYYY-MM-DD).
        end:   ISO date (YYYY-MM-DD).
        limit: max rows (default 500).
    """
    s_d = Date.fromisoformat(start)
    e_d = Date.fromisoformat(end)
    with session_scope() as s:
        rows = s.execute(
            select(GarminActivity)
            .where(GarminActivity.activity_type_normalized.in_(["running", "trail_running", "treadmill_running"]))
            .where(GarminActivity.start_time_utc >= __dt_floor(s_d))
            .where(GarminActivity.start_time_utc <= __dt_ceiling(e_d))
            .order_by(desc(GarminActivity.start_time_utc))
            .limit(limit)
        ).scalars().all()
        return json.dumps([_activity_row(a) for a in rows], default=str)


@mcp.tool()
def db_query_daily_window(start: str, end: str) -> str:
    """Return daily wellness rows (RHR, HRV, sleep, body battery, stress) in [start, end] inclusive.

    Args:
        start: ISO date.
        end: ISO date.
    """
    s_d = Date.fromisoformat(start)
    e_d = Date.fromisoformat(end)
    with session_scope() as s:
        rows = s.execute(
            select(GarminDaily)
            .where(GarminDaily.date >= s_d)
            .where(GarminDaily.date <= e_d)
            .order_by(GarminDaily.date)
        ).scalars().all()
        return json.dumps([_daily_row(d) for d in rows])


@mcp.tool()
def db_query_user_zones() -> str:
    """Return the latest known user metrics (VO2max, LTHR, LT pace, HRmax)."""
    with session_scope() as s:
        m = s.execute(
            select(GarminUserMetric).order_by(desc(GarminUserMetric.measured_at)).limit(1)
        ).scalar_one_or_none()
        if m is None:
            return json.dumps({})
        return json.dumps(
            {
                "measured_at": m.measured_at.isoformat() if m.measured_at else None,
                "vo2max_running": m.vo2max_running,
                "lthr_bpm": m.lthr_bpm,
                "lt_pace_s_per_km": m.lt_pace_s_per_km,
                "max_hr": m.max_hr,
                "fitness_age": m.fitness_age,
            }
        )


@mcp.tool()
def db_query_prior_plan() -> str:
    """Return the active training plan version (most recent), with its sessions.

    Returns ``{}`` if no plan exists yet.
    """
    with session_scope() as s:
        pv = s.execute(
            select(TrainingPlanVersion)
            .where(TrainingPlanVersion.is_active.is_(True))
            .order_by(desc(TrainingPlanVersion.generated_at))
            .limit(1)
        ).scalar_one_or_none()
        if pv is None:
            return json.dumps({})
        sessions = s.execute(
            select(TrainingSession)
            .where(TrainingSession.plan_version_id == pv.id)
            .order_by(TrainingSession.date)
        ).scalars().all()
        goal = s.execute(select(Goal).where(Goal.id == pv.goal_id)).scalar_one_or_none()
        return json.dumps(
            {
                "plan_version_id": pv.id,
                "version": pv.version,
                "generated_at": pv.generated_at.isoformat(),
                "goal": {
                    "type": goal.type,
                    "target_distance_m": goal.target_distance_m,
                    "target_time_s": goal.target_time_s,
                    "race_date": goal.race_date.isoformat() if goal.race_date else None,
                    "frequency_per_week": goal.frequency_per_week,
                    "training_days_iso": goal.training_days_iso,
                    "weeks_total": goal.weeks_total,
                }
                if goal
                else None,
                "rationale_md": pv.rationale_md,
                "feasibility_assessment_md": pv.feasibility_assessment_md,
                "hr_zones_json": pv.hr_zones_json,
                "pace_zones_json": pv.pace_zones_json,
                "sessions": [
                    {
                        "id": x.id,
                        "date": x.date.isoformat(),
                        "status": x.status,
                        "workout_type": x.workout_type,
                        "structure_json": x.structure_json,
                        "targets_json": x.targets_json,
                        "total_distance_km": x.total_distance_km,
                        "total_duration_s_est": x.total_duration_s_est,
                        "notes_md": x.notes_md,
                        "completed_activity_id": x.completed_activity_id,
                    }
                    for x in sessions
                ],
            },
            default=str,
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def __dt_floor(d: Date):
    from datetime import datetime, time, timezone

    return datetime.combine(d, time.min, tzinfo=timezone.utc)


def __dt_ceiling(d: Date):
    from datetime import datetime, time, timezone

    return datetime.combine(d, time.max, tzinfo=timezone.utc)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()

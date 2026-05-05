"""Cursor-driven incremental sync from Garmin → SQLite. Idempotent.

Cursors:
  • garmin_activities: MAX(start_time_utc)
  • garmin_daily:      MAX(date)

Both use INSERT OR IGNORE semantics keyed on the natural key
(``activity_id`` and ``date`` respectively) so re-running the sync is a no-op.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date as Date
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from ..db.models import GarminActivity, GarminDaily, GarminUserMetric
from ..db.session import session_scope
from .client import GarminClient


@dataclass
class SyncStats:
    activities_inserted: int = 0
    daily_inserted: int = 0
    user_metrics_inserted: int = 0
    activities_already_present: int = 0
    daily_already_present: int = 0


# ---------------------------------------------------------------------------
# Cursors
# ---------------------------------------------------------------------------


def activity_cursor(s: Session) -> datetime:
    row = s.execute(select(GarminActivity.start_time_utc).order_by(
        GarminActivity.start_time_utc.desc()
    ).limit(1)).scalar()
    if row is None:
        return datetime(1970, 1, 1, tzinfo=timezone.utc)
    return row.replace(tzinfo=timezone.utc) if row.tzinfo is None else row


def daily_cursor(s: Session) -> Date:
    row = s.execute(
        select(GarminDaily.date).order_by(GarminDaily.date.desc()).limit(1)
    ).scalar()
    if row is None:
        return Date(1970, 1, 1)
    return row


# ---------------------------------------------------------------------------
# Activity-type normalization (powers the auto-pause matcher)
# ---------------------------------------------------------------------------

_RUNNING_TYPES = {
    "running",
    "trail_running",
    "treadmill_running",
    "track_running",
    "indoor_running",
    "ultra_run",
    "obstacle_run",
}


def normalize_activity_type(raw: str | None) -> str:
    if not raw:
        return "other"
    key = raw.lower()
    if "trail" in key:
        return "trail_running"
    if "treadmill" in key or "indoor_running" in key:
        return "treadmill_running"
    if "track" in key:
        return "running"
    if key in _RUNNING_TYPES or "run" in key:
        return "running"
    if "cycl" in key or "bik" in key:
        return "cycling"
    if "swim" in key:
        return "swimming"
    return "other"


# ---------------------------------------------------------------------------
# Conversion + upsert
# ---------------------------------------------------------------------------


def _activity_to_row(a: dict[str, Any]) -> dict[str, Any]:
    raw_type = (a.get("activityType") or {}).get("typeKey") or a.get("type")
    start_gmt = a.get("startTimeGMT") or a.get("startTimeLocal")
    start_local = a.get("startTimeLocal")
    return {
        "activity_id": str(a.get("activityId") or a.get("activity_id")),
        "type": str(raw_type or "unknown"),
        "activity_type_normalized": normalize_activity_type(raw_type),
        "start_time_utc": _parse_iso(start_gmt),
        "start_time_local": _parse_iso(start_local) if start_local else None,
        "distance_m": _f(a.get("distance")),
        "duration_s": _f(a.get("duration")),
        "avg_hr": _f(a.get("averageHR") or a.get("avg_hr")),
        "max_hr": _f(a.get("maxHR") or a.get("max_hr")),
        "avg_pace_s_per_km": _avg_pace(a),
        "elevation_gain_m": _f(a.get("elevationGain")),
        "training_effect_aerobic": _f(a.get("trainingEffectAerobic")),
        "training_effect_anaerobic": _f(a.get("trainingEffectAnaerobic")),
        "training_load": _f(a.get("activityTrainingLoad") or a.get("training_load")),
        "raw_json": a,
    }


def _f(x: Any) -> float | None:
    if x is None:
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _avg_pace(a: dict[str, Any]) -> float | None:
    p = a.get("averagePace") or a.get("avg_pace_s_per_km")
    if p:
        return _f(p)
    distance = _f(a.get("distance"))
    duration = _f(a.get("duration"))
    if distance and duration and distance > 0:
        return duration / (distance / 1000.0)
    return None


def _parse_iso(s: Any) -> datetime:
    if not s:
        return datetime(1970, 1, 1, tzinfo=timezone.utc)
    if isinstance(s, datetime):
        return s.astimezone(timezone.utc) if s.tzinfo else s.replace(tzinfo=timezone.utc)
    text = str(s).replace("Z", "+00:00")
    dt = datetime.fromisoformat(text)
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _daily_to_row(snap: dict[str, Any]) -> dict[str, Any]:
    """Garmin's daily snapshot is a bag of nested objects — extract the fields we use."""
    d_str = snap.get("date")
    d = Date.fromisoformat(d_str) if isinstance(d_str, str) else d_str
    rhr = (snap.get("rhr") or {}).get("restingHeartRate") if isinstance(snap.get("rhr"), dict) else None
    hrv_obj = snap.get("hrv") or {}
    hrv_val = hrv_obj.get("lastNightAvg") if isinstance(hrv_obj, dict) else None
    sleep = (snap.get("sleep") or {}).get("dailySleepDTO") or {}
    bb = snap.get("body_battery") or {}
    stress = snap.get("stress") or {}
    return {
        "date": d,
        "resting_hr": _f(rhr),
        "hrv_overnight": _f(hrv_val),
        "sleep_score": _f(sleep.get("sleepScore")),
        "sleep_duration_s": _f(sleep.get("sleepTimeSeconds")),
        "body_battery_max": _f(bb.get("max")) if isinstance(bb, dict) else None,
        "body_battery_min": _f(bb.get("min")) if isinstance(bb, dict) else None,
        "stress_avg": _f(stress.get("avgStressLevel")) if isinstance(stress, dict) else None,
        "raw_json": snap,
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def sync(client: GarminClient, *, days_back_floor: int = 180) -> SyncStats:
    """Pull data newer than the cursors. ``days_back_floor`` only applies on first run."""
    client.login_or_resume()
    stats = SyncStats()

    with session_scope() as s:
        a_cursor = activity_cursor(s)
        d_cursor = daily_cursor(s)
        floor = datetime.now(timezone.utc) - timedelta(days=days_back_floor)
        a_after = max(a_cursor, floor)

        # Activities
        for activity in client.iter_activities(after=a_after):
            row = _activity_to_row(activity)
            stmt = sqlite_insert(GarminActivity).values(**row)
            stmt = stmt.on_conflict_do_nothing(index_elements=[GarminActivity.activity_id])
            res = s.execute(stmt)
            if res.rowcount and res.rowcount > 0:
                stats.activities_inserted += 1
            else:
                stats.activities_already_present += 1

        # Daily wellness — fill in missing days from cursor → today
        today = datetime.now(timezone.utc).date()
        cursor_floor = max(d_cursor + timedelta(days=1), (today - timedelta(days=days_back_floor)))
        d = cursor_floor
        while d <= today:
            try:
                snap = client.get_daily_health_snapshot(d)
            except Exception:
                d += timedelta(days=1)
                continue
            row = _daily_to_row(snap)
            if row["date"] is None:
                d += timedelta(days=1)
                continue
            stmt = sqlite_insert(GarminDaily).values(**row)
            stmt = stmt.on_conflict_do_nothing(index_elements=[GarminDaily.date])
            res = s.execute(stmt)
            if res.rowcount and res.rowcount > 0:
                stats.daily_inserted += 1
            else:
                stats.daily_already_present += 1
            d += timedelta(days=1)

        # User metrics — store one row per measurement timestamp
        try:
            metrics = client.get_user_metrics()
        except Exception:
            metrics = {}
        if metrics:
            row = _user_metrics_to_row(metrics)
            if row:
                stmt = sqlite_insert(GarminUserMetric).values(**row)
                stmt = stmt.on_conflict_do_nothing(index_elements=[GarminUserMetric.measured_at])
                res = s.execute(stmt)
                if res.rowcount and res.rowcount > 0:
                    stats.user_metrics_inserted += 1

    return stats


def _user_metrics_to_row(m: dict[str, Any]) -> dict[str, Any] | None:
    vo2 = m.get("vo2max") or {}
    th = m.get("thresholds") or {}
    cd = vo2.get("calendarDate") or th.get("calendarDate")
    if not cd:
        return None
    measured_at = datetime.fromisoformat(cd) if isinstance(cd, str) else cd
    if isinstance(measured_at, Date) and not isinstance(measured_at, datetime):
        measured_at = datetime.combine(measured_at, datetime.min.time(), tzinfo=timezone.utc)

    lt_speed = th.get("speed")
    lt_pace = (1000.0 / float(lt_speed)) if lt_speed else None

    return {
        "measured_at": measured_at,
        "vo2max_running": _f(vo2.get("vo2MaxValue")),
        "lthr_bpm": _f(th.get("heartRate")),
        "lt_pace_s_per_km": lt_pace,
        "max_hr": _f(m.get("max_hr")),
        "fitness_age": _f(vo2.get("fitnessAge")),
        "raw_json": m,
    }

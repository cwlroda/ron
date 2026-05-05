"""Auto-pause matcher + 2-consecutive-misses rule.

The matcher must:
  - match a treadmill run with no GPS but matching distance/duration
  - reject cycling on a planned-running day
  - mark 1 miss as a soft warning (status=skipped, no auto_pause fires)
  - fire auto_pause only after 2 consecutive misses
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.coach.auto_pause import run_auto_pause_check
from app.db.models import GarminActivity, Goal, TrainingPlanVersion, TrainingSession
from app.db.session import session_scope


def _today(monkeypatch, anchor: date) -> None:
    """Force today_sgt() to return the given anchor date."""
    import app.config as cfg

    def fake_now():
        from datetime import datetime
        return datetime.combine(anchor, datetime.min.time().replace(hour=12), tzinfo=cfg.SG_TZ)

    monkeypatch.setattr(cfg, "now_sgt", fake_now)
    monkeypatch.setattr(cfg, "today_sgt", lambda: anchor)


def _seed_plan(s, sessions_spec: list[tuple[date, str, float, float | None]]) -> int:
    g = Goal(
        type="time",
        target_distance_m=10_000,
        target_time_s=2400,
        race_date=date(2026, 8, 1),
        frequency_per_week=4,
        training_days_iso="MO,WE,FR,SU",
        weeks_total=12,
        status="active",
    )
    s.add(g)
    s.flush()
    pv = TrainingPlanVersion(
        goal_id=g.id,
        version=1,
        rationale_md="seed",
        feasibility_assessment_md="seed",
        hr_zones_json={},
        pace_zones_json={},
        full_plan_json={},
        is_active=True,
        validation_passed=True,
    )
    s.add(pv)
    s.flush()
    for d, wt, dist, dur in sessions_spec:
        s.add(
            TrainingSession(
                plan_version_id=pv.id,
                date=d,
                status="scheduled",
                workout_type=wt,
                structure_json={},
                targets_json={},
                total_distance_km=dist,
                total_duration_s_est=dur,
                notes_md="",
            )
        )
    return pv.id


def _seed_activity(s, *, day: date, type_norm: str, distance_km: float, duration_s: float) -> None:
    s.add(
        GarminActivity(
            activity_id=f"fixture-{day.isoformat()}-{type_norm}",
            type=type_norm,
            activity_type_normalized=type_norm,
            start_time_utc=datetime.combine(day, datetime.min.time().replace(hour=23), tzinfo=timezone.utc),
            distance_m=distance_km * 1000,
            duration_s=duration_s,
            avg_hr=140,
            raw_json={},
        )
    )


def test_treadmill_match_no_gps(fresh_db, monkeypatch):
    today = date(2026, 5, 11)
    yesterday = today - timedelta(days=1)
    _today(monkeypatch, today)

    with session_scope() as s:
        _seed_plan(s, [(yesterday, "easy", 6.0, 6.0 * 320)])
        _seed_activity(s, day=yesterday, type_norm="treadmill_running", distance_km=6.2, duration_s=2050)

    result = run_auto_pause_check()
    assert result["matched"] == 1
    assert result["skipped"] == 0
    assert result["auto_pause_fired"] is False


def test_cycling_does_not_match_run(fresh_db, monkeypatch):
    today = date(2026, 5, 11)
    yesterday = today - timedelta(days=1)
    _today(monkeypatch, today)

    with session_scope() as s:
        _seed_plan(s, [(yesterday, "easy", 6.0, 6.0 * 320)])
        # Cycling 25 km / 60 min — not a run
        _seed_activity(s, day=yesterday, type_norm="cycling", distance_km=25.0, duration_s=3600)

    result = run_auto_pause_check()
    assert result["matched"] == 0
    assert result["skipped"] == 1
    assert result["auto_pause_fired"] is False


def test_one_miss_does_not_fire_auto_pause(fresh_db, monkeypatch):
    today = date(2026, 5, 11)
    yesterday = today - timedelta(days=1)
    _today(monkeypatch, today)

    with session_scope() as s:
        _seed_plan(s, [(yesterday, "easy", 6.0, 6.0 * 320)])
        # No activity at all

    result = run_auto_pause_check()
    assert result["matched"] == 0
    assert result["skipped"] == 1
    assert result["auto_pause_fired"] is False


def test_two_consecutive_misses_fires_auto_pause(fresh_db, monkeypatch):
    today = date(2026, 5, 11)
    _today(monkeypatch, today)

    with session_scope() as s:
        _seed_plan(
            s,
            [
                (today - timedelta(days=2), "easy", 6.0, 6.0 * 320),  # missed
                (today - timedelta(days=1), "easy", 6.0, 6.0 * 320),  # missed
            ],
        )

    result = run_auto_pause_check()
    assert result["matched"] == 0
    assert result["skipped"] == 2
    assert result["auto_pause_fired"] is True

    with session_scope() as s:
        g = s.execute(select(Goal)).scalar_one()
        assert g.status == "paused"


def test_completed_breaks_consecutive_streak(fresh_db, monkeypatch):
    today = date(2026, 5, 11)
    _today(monkeypatch, today)

    with session_scope() as s:
        _seed_plan(
            s,
            [
                (today - timedelta(days=3), "easy", 6.0, 6.0 * 320),  # MISS
                (today - timedelta(days=2), "easy", 6.0, 6.0 * 320),  # COMPLETE
                (today - timedelta(days=1), "easy", 6.0, 6.0 * 320),  # MISS
            ],
        )
        # Activity for day-2 only
        _seed_activity(
            s,
            day=today - timedelta(days=2),
            type_norm="running",
            distance_km=6.0,
            duration_s=6.0 * 320,
        )

    result = run_auto_pause_check()
    assert result["matched"] == 1
    assert result["skipped"] == 2
    # Most-recent run of skipped is just 1 (day-1) — completed breaks the streak
    assert result["auto_pause_fired"] is False

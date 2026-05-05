"""End-to-end happy path through the FakeCoach pipeline.

This test mirrors what ``scripts/seed_demo.py`` does, asserting:
  • Garmin sync writes the expected row counts.
  • initial_plan trigger produces a valid CoachResponse + flattened sessions.
  • The API surface returns the populated plan.

Marked ``e2e`` so it runs separately from unit tests via
``just test-e2e`` / ``pytest -m e2e``.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select


@pytest.mark.e2e
def test_full_demo_flow(fresh_db, monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("COACH_MODE", "fake")

    from app.coach import triggers
    from app.db.models import (
        ClaudeCodeRun,
        GarminActivity,
        GarminDaily,
        Goal,
        TrainingPlanVersion,
        TrainingSession,
    )
    from app.db.session import session_scope
    from app.garmin.client import FixtureGarminClient, synthetic_six_months
    from app.garmin.sync import sync as run_sync
    from app.main import create_app

    # 1. Synthetic 6-month fixture
    fixture_path = tmp_path / "garmin_6mo.json"
    fixture_path.write_text(json.dumps(synthetic_six_months(date(2026, 5, 1)), default=str))

    # 2. Sync
    client = FixtureGarminClient(fixture_path)
    stats = run_sync(client, days_back_floor=200)
    assert stats.activities_inserted > 50
    assert stats.daily_inserted > 100

    # 3. Goal + initial plan
    with session_scope() as s:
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
        goal_id = g.id

    inv = triggers.initial_plan(goal_id)
    assert inv.validation_passed
    assert inv.plan_version_id is not None

    with session_scope() as s:
        n_runs = s.execute(select(func.count()).select_from(ClaudeCodeRun)).scalar_one()
        n_pvs = s.execute(select(func.count()).select_from(TrainingPlanVersion)).scalar_one()
        n_ts = s.execute(select(func.count()).select_from(TrainingSession)).scalar_one()
        n_acts = s.execute(select(func.count()).select_from(GarminActivity)).scalar_one()
        n_daily = s.execute(select(func.count()).select_from(GarminDaily)).scalar_one()

    assert n_runs == 1
    assert n_pvs == 1
    assert n_ts == 84  # 12 weeks × 7 days
    assert n_acts > 50
    assert n_daily > 100

    # 4. API surface returns the populated plan
    app = create_app()
    with TestClient(app) as client:
        r = client.get("/goals/active")
        assert r.status_code == 200
        assert r.json()["id"] == goal_id

        r = client.get("/plan/active")
        assert r.status_code == 200
        plan = r.json()
        assert plan["is_active"] is True
        assert plan["validation_passed"] is True

        r = client.get("/sessions")
        assert r.status_code == 200
        assert len(r.json()) == 84

        r = client.get("/history/plans")
        assert r.status_code == 200
        assert len(r.json()) == 1
        assert r.json()[0]["trigger_type"] == "initial_plan"

        r = client.get("/settings/cost")
        assert r.status_code == 200
        assert r.json()["runs_today"] == 1

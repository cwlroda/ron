"""Populate the local SQLite with a demo dataset end-to-end:

  1. Run alembic migrations (idempotent)
  2. Generate or load the synthetic 6-month Garmin fixture
  3. Run the parent-side Garmin sync (FixtureGarminClient → SQLite)
  4. Insert a sample 12-week 10K goal
  5. Fire the ``initial_plan`` trigger via FakeCoach
  6. Print a one-page summary of what landed in the DB

Usage:
    COACH_MODE=fake just seed-demo
    # or:
    COACH_MODE=fake uv run python scripts/seed_demo.py

This script never touches the real Claude Code subprocess and never burns
subscription quota. The whole pipeline runs offline.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main() -> int:
    os.environ.setdefault("COACH_MODE", "fake")

    from alembic import command
    from alembic.config import Config

    from app.config import REPO_ROOT, settings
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
    from sqlalchemy import func, select

    # 1. Migrations
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", settings().db_url)
    command.upgrade(cfg, "head")
    print(f"✓ migrations applied → {settings().db_url}")

    # 2. Fixture
    fixture_path = REPO_ROOT / "backend" / "tests" / "fixtures" / "garmin_6mo.json"
    if not fixture_path.exists():
        fixture_path.parent.mkdir(parents=True, exist_ok=True)
        fixture_path.write_text(
            json.dumps(synthetic_six_months(date.today()), default=str)
        )
        print(f"✓ generated fixture {fixture_path.relative_to(REPO_ROOT)}")
    else:
        print(f"✓ using existing fixture {fixture_path.relative_to(REPO_ROOT)}")

    # 3. Sync into DB
    client = FixtureGarminClient(fixture_path)
    stats = run_sync(client, days_back_floor=200)
    print(
        f"✓ synced: {stats.activities_inserted} activities, {stats.daily_inserted} daily, "
        f"{stats.user_metrics_inserted} metric rows"
    )

    # 4. Goal
    with session_scope() as s:
        existing = s.execute(
            select(Goal).where(Goal.status == "active")
        ).scalar_one_or_none()
        if existing is None:
            g = Goal(
                type="time",
                target_distance_m=10_000,
                target_time_s=2400,  # 40:00
                race_date=date.today() + timedelta(weeks=12),
                frequency_per_week=4,
                training_days_iso="MO,WE,FR,SU",
                weeks_total=12,
                status="active",
            )
            s.add(g)
            s.flush()
            goal_id = g.id
            print(f"✓ inserted goal {goal_id}: 10K in 40:00, 12 weeks")
        else:
            goal_id = existing.id
            print(f"✓ reusing active goal {goal_id}")

    # 5. Initial plan via FakeCoach
    inv = triggers.initial_plan(goal_id)
    print(
        f"✓ initial_plan: validation_passed={inv.validation_passed}, "
        f"plan_version={inv.plan_version_id}, run_id={inv.run_id}"
    )
    if not inv.validation_passed:
        print(f"  error: {inv.error_md}")
        return 1

    # 6. Summary
    with session_scope() as s:
        n_acts = s.execute(select(func.count()).select_from(GarminActivity)).scalar_one()
        n_daily = s.execute(select(func.count()).select_from(GarminDaily)).scalar_one()
        n_runs = s.execute(select(func.count()).select_from(ClaudeCodeRun)).scalar_one()
        n_pvs = s.execute(select(func.count()).select_from(TrainingPlanVersion)).scalar_one()
        n_ts = s.execute(select(func.count()).select_from(TrainingSession)).scalar_one()

    print()
    print("DB summary:")
    print(f"  garmin_activities: {n_acts}")
    print(f"  garmin_daily:      {n_daily}")
    print(f"  claude_code_runs:  {n_runs}")
    print(f"  training_plan_versions: {n_pvs}")
    print(f"  training_sessions: {n_ts}")
    print()
    print(f"Run `just dev` to view at http://localhost:5173")
    return 0


if __name__ == "__main__":
    sys.exit(main())

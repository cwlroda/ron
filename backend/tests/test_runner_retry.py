"""Coach runner: schema-validation failure → retry once with error appended → success.

We drive the FakeCoach via ``RON_FAKE_FAIL_FIRST`` to make the first invocation
write invalid JSON; the second invocation produces a valid plan.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select

from app.config import REPO_ROOT
from app.db.models import ClaudeCodeRun, Goal, PlanEvent, TrainingPlanVersion, TrainingSession
from app.db.session import session_scope


def _seed_goal() -> int:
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
        return g.id


def test_runner_retries_on_validation_fail(fresh_db, tmp_path, monkeypatch) -> None:
    # Trigger the FakeCoach's "fail first" mode.
    marker = tmp_path / "fail-first.marker"
    marker.touch()
    monkeypatch.setenv("RON_FAKE_FAIL_FIRST", str(marker))
    monkeypatch.setenv("COACH_MODE", "fake")

    from app.coach import triggers  # imported after env is set

    goal_id = _seed_goal()
    result = triggers.initial_plan(goal_id)

    # Validation should have failed first then succeeded
    assert result.validation_passed
    assert result.response is not None

    with session_scope() as s:
        # Two ClaudeCodeRun rows: one failed, one succeeded
        rows = s.execute(
            select(ClaudeCodeRun).order_by(ClaudeCodeRun.started_at)
        ).scalars().all()
        assert len(rows) == 2
        assert rows[0].validation_passed is False
        assert rows[1].validation_passed is True

        # Exactly one TrainingPlanVersion (only the successful retry persists a plan)
        pvs = s.execute(select(TrainingPlanVersion)).scalars().all()
        assert len(pvs) == 1

        # Sessions populated
        sessions = s.execute(
            select(TrainingSession).where(TrainingSession.plan_version_id == pvs[0].id)
        ).scalars().all()
        assert len(sessions) >= 12 * 7  # 12 weeks × 7 days

        # PlanEvent points at the successful retry run
        ev = s.execute(select(PlanEvent)).scalars().first()
        assert ev.claude_code_run_id == rows[1].id


def test_runner_succeeds_first_time_when_no_marker(fresh_db, monkeypatch) -> None:
    monkeypatch.setenv("COACH_MODE", "fake")

    from app.coach import triggers

    goal_id = _seed_goal()
    result = triggers.initial_plan(goal_id)
    assert result.validation_passed
    assert result.response is not None

    with session_scope() as s:
        rows = s.execute(select(ClaudeCodeRun)).scalars().all()
        assert len(rows) == 1
        assert rows[0].validation_passed is True
        assert rows[0].total_cost_usd == 0.0  # FakeCoach reports zero cost

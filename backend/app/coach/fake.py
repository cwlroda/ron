"""FakeCoach: a deterministic stand-in for ``claude -p``.

When ``COACH_MODE=fake``, the runner spawns this module instead of `claude`.
It accepts the same general I/O contract:
  • reads the prompt (we ignore content beyond goal extraction),
  • emits stream-json-shaped NDJSON to stdout,
  • writes a valid ``CoachResponse`` JSON to ``$RESULT_PATH``.

It is also used by ``test_runner_retry`` — when ``RON_FAKE_FAIL_FIRST=<path>``
points to a marker file, the FIRST invocation writes an *invalid* result.json
and exits 0; the marker is then deleted so the SECOND invocation succeeds.
This lets us drive the runner's retry-on-validation-fail path without coupling
test code to subprocess implementation details.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

# We intentionally don't import the test factory here — it lives in tests/.
# Build a minimal self-contained plan instead.
from ..schemas.coach_response import (
    CoachResponse,
    DataUsed,
    DataUsedWindow,
    EnvAdjustment,
    FeasibilityAssessment,
    FeasibilityVerdict,
    HRRange,
    HRZoneBound,
    HRZoneSpec,
    InvariantSelfCheck,
    NextReview,
    PaceRange,
    PaceZoneBound,
    PaceZoneSpec,
    Phase,
    ReadinessFallback,
    SegmentKind,
    Session,
    StructuredSegment,
    TargetSpec,
    WeeklyBlock,
    WorkoutType,
    ZoneMethodHR,
    ZoneMethodPace,
)

ISO_DOW = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


# ---------------------------------------------------------------------------
# Plan generator (deterministic, structurally valid w.r.t. the 18 invariants)
# ---------------------------------------------------------------------------


def _easy(d: date, km: float) -> Session:
    return Session(
        date_local=d,
        day_of_week=ISO_DOW[d.weekday()],
        type=WorkoutType.easy,
        structured_segments=[
            StructuredSegment(
                kind=SegmentKind.main,
                distance_m=km * 1000,
                target_pace_range=PaceRange(lo_pace_s_per_km=320, hi_pace_s_per_km=350),
                target_hr_range=HRRange(lo_bpm=130, hi_bpm=150),
                target_rpe=4,
            )
        ],
        total_distance_km=km,
        total_duration_s_est=km * 320,
        intensity_minutes_z3plus=0,
        env_adjustment=EnvAdjustment(
            dewpoint_c_assumed=24.0, pace_penalty_pct=10.0, hr_cap_bpm=160
        ),
    )


def _long(d: date, km: float) -> Session:
    return Session(
        date_local=d,
        day_of_week=ISO_DOW[d.weekday()],
        type=WorkoutType.long,
        structured_segments=[
            StructuredSegment(kind=SegmentKind.main, distance_m=km * 1000)
        ],
        total_distance_km=km,
        total_duration_s_est=km * 340,
        intensity_minutes_z3plus=0,
        env_adjustment=EnvAdjustment(
            dewpoint_c_assumed=24.0, pace_penalty_pct=10.0, hr_cap_bpm=160
        ),
    )


def _threshold(d: date, km: float) -> Session:
    return Session(
        date_local=d,
        day_of_week=ISO_DOW[d.weekday()],
        type=WorkoutType.threshold,
        structured_segments=[
            StructuredSegment(kind=SegmentKind.warmup, distance_m=2000),
            StructuredSegment(
                kind=SegmentKind.main,
                distance_m=5000,
                target_pace_range=PaceRange(lo_pace_s_per_km=240, hi_pace_s_per_km=255),
                target_hr_range=HRRange(lo_bpm=160, hi_bpm=170),
                target_rpe=7,
            ),
            StructuredSegment(kind=SegmentKind.cooldown, distance_m=2000),
        ],
        total_distance_km=km,
        total_duration_s_est=km * 290,
        intensity_minutes_z3plus=22,
        env_adjustment=EnvAdjustment(
            dewpoint_c_assumed=24.0, pace_penalty_pct=8.0, hr_cap_bpm=170
        ),
        fallback_if_low_readiness=ReadinessFallback(kind="swap_easy"),
    )


def _rest(d: date) -> Session:
    return Session(
        date_local=d,
        day_of_week=ISO_DOW[d.weekday()],
        type=WorkoutType.rest,
        structured_segments=[StructuredSegment(kind=SegmentKind.main, duration_s=0)],
        total_distance_km=0.0,
        total_duration_s_est=0.0,
        intensity_minutes_z3plus=0,
    )


_PHASE_MULTS = (
    (Phase.base, 0.95),
    (Phase.base, 1.00),
    (Phase.base, 1.05),
    (Phase.base, 1.10),
    (Phase.build, 1.05),
    (Phase.build, 1.15),
    (Phase.build, 0.85),
    (Phase.build, 0.93),
    (Phase.peak, 1.10),
    (Phase.peak, 1.10),
    (Phase.taper, 0.80),
    (Phase.taper, 0.55),
)


def build_default_plan(start: date, weeks: int, goal: dict[str, Any]) -> CoachResponse:
    """Build a deterministic 12-week-style plan, scaled to ``weeks``."""
    weeks = max(4, min(weeks, 16))
    schedule = list(_PHASE_MULTS[:weeks])
    sessions: list[Session] = []
    weekly_blocks: list[WeeklyBlock] = []

    base_long = 12.0
    base_easy = 6.5
    base_thresh = 9.0

    # Walk forward to the next Monday from `start` so weekday slots line up.
    while start.weekday() != 0:
        start += timedelta(days=1)

    for w, (phase, mult) in enumerate(schedule):
        long_km = round(base_long * mult, 1)
        easy_km = round(base_easy * mult, 1)
        thresh_km = round(base_thresh * mult, 1)
        wk_start = start + timedelta(weeks=w)
        wed_is_quality = phase in (Phase.build, Phase.peak)

        sessions.append(_easy(wk_start, easy_km))
        sessions.append(_rest(wk_start + timedelta(days=1)))
        sessions.append(
            _threshold(wk_start + timedelta(days=2), thresh_km)
            if wed_is_quality
            else _easy(wk_start + timedelta(days=2), easy_km)
        )
        sessions.append(_easy(wk_start + timedelta(days=3), easy_km))
        sessions.append(_easy(wk_start + timedelta(days=4), easy_km))
        sessions.append(_rest(wk_start + timedelta(days=5)))
        sessions.append(_long(wk_start + timedelta(days=6), long_km))

        wed_km = thresh_km if wed_is_quality else easy_km
        wk_total = easy_km + wed_km + easy_km + easy_km + long_km
        weekly_blocks.append(
            WeeklyBlock(
                week_index=w,
                phase=phase,
                target_volume_km=round(wk_total, 1),
                target_quality_sessions=1 if wed_is_quality else 0,
                theme_md=f"week {w}: {phase.value}",
            )
        )

    return CoachResponse(
        feasibility_assessment=FeasibilityAssessment(
            verdict=FeasibilityVerdict.realistic,
            target=TargetSpec(
                distance_m=goal.get("target_distance_m") or 10_000,
                time_s=goal.get("target_time_s") or 2400,
            ),
            projected_gain_pct=3.0,
            math_md="FakeCoach deterministic plan; no math performed.",
        ),
        hr_zones=HRZoneSpec(
            method=ZoneMethodHR.lthr_friel_7,
            source_values={"lthr": 170.0},
            bounds=[
                HRZoneBound(zone=z, lo_bpm=130 + z * 5, hi_bpm=130 + (z + 1) * 5, label=f"Z{z}")
                for z in range(1, 8)
            ],
            derivation_md="Fixture LTHR=170 (FakeCoach).",
        ),
        pace_zones=PaceZoneSpec(
            method=ZoneMethodPace.vdot,
            vdot=49.5,
            bounds=[
                PaceZoneBound(zone="E", lo_pace_s_per_km=300, hi_pace_s_per_km=340, label="Easy"),
                PaceZoneBound(zone="M", lo_pace_s_per_km=270, hi_pace_s_per_km=285, label="Marathon"),
                PaceZoneBound(zone="T", lo_pace_s_per_km=255, hi_pace_s_per_km=265, label="Threshold"),
                PaceZoneBound(zone="I", lo_pace_s_per_km=230, hi_pace_s_per_km=240, label="Interval"),
                PaceZoneBound(zone="R", lo_pace_s_per_km=215, hi_pace_s_per_km=225, label="Repetition"),
            ],
            derivation_md="Fixture VDOT 49.5 (FakeCoach).",
        ),
        weekly_blocks=weekly_blocks,
        sessions=sessions,
        data_used=DataUsed(
            activities_window=DataUsedWindow(
                start=start - timedelta(days=180), end=start, count=72
            ),
            daily_window=DataUsedWindow(
                start=start - timedelta(days=180), end=start, count=180
            ),
            vo2max_latest=49.5,
            lthr_source="fixture",
            weather_source="fakecoach",
        ),
        invariants_self_check=[
            InvariantSelfCheck(id=f"I{i:02d}", passed=True, note="") for i in range(1, 19)
        ],
        rationale_md="FakeCoach deterministic plan. Replace with real Claude Code subprocess in production (COACH_MODE=real).",
        coach_notes_md="This plan came from FakeCoach; no actual coaching took place.",
        next_review_at=NextReview(
            iso=datetime.combine(start + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc),
            trigger_hint="morning_check",
        ),
        confidence=0.5,
    )


# ---------------------------------------------------------------------------
# Stream-json emitter (matches Claude Code's NDJSON shape closely enough for
# the runner to parse the final ``result`` event).
# ---------------------------------------------------------------------------


def _emit(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def _check_fail_marker() -> bool:
    """Return True iff this invocation should produce an INVALID result.json.

    The first time this runs with ``RON_FAKE_FAIL_FIRST`` pointing at a marker
    file, we delete the marker and return True. Subsequent calls return False.
    """
    marker = os.environ.get("RON_FAKE_FAIL_FIRST")
    if not marker:
        return False
    p = Path(marker)
    if p.exists():
        p.unlink()
        return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--goal-json", default="{}")
    parser.add_argument("--start-date", default=None)
    parser.add_argument("--weeks", type=int, default=12)
    parser.add_argument("--prompt-path", default=None)
    args = parser.parse_args()

    session_id = str(uuid.uuid4())

    # Init event
    _emit(
        {
            "type": "system",
            "subtype": "init",
            "session_id": session_id,
            "model": "fake-coach",
            "tools": ["Read", "Write", "mcp__rondb__db_query_activities_window"],
        }
    )
    _emit(
        {
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [
                    {
                        "type": "text",
                        "text": "Reading goal context, building plan, writing to $RESULT_PATH.",
                    }
                ],
            },
        }
    )

    goal = json.loads(args.goal_json)
    start = (
        date.fromisoformat(args.start_date) if args.start_date else date.today()
    )
    weeks = goal.get("weeks_total", args.weeks)
    plan = build_default_plan(start=start, weeks=weeks, goal=goal)

    result_path = os.environ.get("RESULT_PATH")
    if not result_path:
        _emit({"type": "result", "subtype": "error", "is_error": True, "error": "RESULT_PATH not set"})
        return 1

    target = Path(result_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if _check_fail_marker():
        target.write_text('{"this_is": "intentionally invalid", "schema_version": "0.0.0"}')
    else:
        target.write_text(plan.model_dump_json(indent=2))

    # Final result event
    _emit(
        {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "session_id": session_id,
            "total_cost_usd": 0.0,
            "num_turns": 1,
            "stop_reason": "end_turn",
            "duration_ms": 10,
        }
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Builders for CoachResponse objects in tests. Default = a valid plan; tweak
fields to construct invariant-violating plans.

Layout per week (Mon-start, 5 runs + 2 rests):
    MO Easy   TU Rest   WE Threshold (or Easy in base)   TH Easy
    FR Easy   SA Rest   SU Long
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.schemas.coach_response import (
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
    Session,
    SegmentKind,
    StructuredSegment,
    TargetSpec,
    WeeklyBlock,
    WorkoutType,
    ZoneMethodHR,
    ZoneMethodPace,
)

ISO_DOW = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def _easy_segment(distance_km: float = 6.0) -> StructuredSegment:
    return StructuredSegment(
        kind=SegmentKind.main,
        distance_m=distance_km * 1000,
        target_pace_range=PaceRange(lo_pace_s_per_km=320, hi_pace_s_per_km=350),
        target_hr_range=HRRange(lo_bpm=130, hi_bpm=150),
        target_rpe=4,
    )


def _make_easy(d: date, distance_km: float = 6.0) -> Session:
    return Session(
        date_local=d,
        day_of_week=ISO_DOW[d.weekday()],
        type=WorkoutType.easy,
        structured_segments=[_easy_segment(distance_km)],
        total_distance_km=distance_km,
        total_duration_s_est=distance_km * 320,
        intensity_minutes_z3plus=0,
        env_adjustment=EnvAdjustment(dewpoint_c_assumed=24.0, pace_penalty_pct=10.0, hr_cap_bpm=160),
    )


def _make_long(d: date, distance_km: float = 14.0) -> Session:
    return Session(
        date_local=d,
        day_of_week=ISO_DOW[d.weekday()],
        type=WorkoutType.long,
        structured_segments=[_easy_segment(distance_km)],
        total_distance_km=distance_km,
        total_duration_s_est=distance_km * 340,
        intensity_minutes_z3plus=0,
        env_adjustment=EnvAdjustment(dewpoint_c_assumed=24.0, pace_penalty_pct=10.0, hr_cap_bpm=160),
    )


def _make_threshold(d: date, distance_km: float = 9.0) -> Session:
    """Total ~9 km: 2 km warm + 5 km hard at threshold + 2 km cool. Z3+ ≈ 22 min."""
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
        total_distance_km=distance_km,
        total_duration_s_est=distance_km * 290,
        intensity_minutes_z3plus=22,  # only the hard 5 km counts as Z3+
        env_adjustment=EnvAdjustment(dewpoint_c_assumed=24.0, pace_penalty_pct=8.0, hr_cap_bpm=170),
        fallback_if_low_readiness=ReadinessFallback(kind="swap_easy", notes="downgrade to Z2 if HRV low"),
    )


def _make_rest(d: date) -> Session:
    return Session(
        date_local=d,
        day_of_week=ISO_DOW[d.weekday()],
        type=WorkoutType.rest,
        structured_segments=[StructuredSegment(kind=SegmentKind.main, duration_s=0)],
        total_distance_km=0.0,
        total_duration_s_est=0.0,
        intensity_minutes_z3plus=0,
    )


# Phase multipliers chosen so all 18 invariants pass.
# Build phase: 1.05, 1.15, 0.85 (cutback ≥20% from 1.15), 1.10
# Peak phase:  1.20, 1.20  (no I01 check since I01 only fires on build→build)
# Taper:       0.85, 0.55
PHASE_MULTS = (
    (Phase.base, 0.95),
    (Phase.base, 1.00),
    (Phase.base, 1.05),
    (Phase.base, 1.10),
    (Phase.build, 1.05),
    (Phase.build, 1.15),
    (Phase.build, 0.85),  # cutback (≥26% drop)
    (Phase.build, 0.93),  # ≤110% of 0.85 = 0.935
    (Phase.peak, 1.10),
    (Phase.peak, 1.10),
    (Phase.taper, 0.80),
    (Phase.taper, 0.55),
)


def build_valid_plan(start: date | None = None) -> CoachResponse:
    """Return a 12-week plan that should pass all 18 invariants."""
    start = start or date(2026, 5, 11)  # a Monday

    base_long_km = 12.0
    base_easy_km = 6.5
    base_threshold_km = 9.0

    sessions: list[Session] = []
    weekly_blocks: list[WeeklyBlock] = []

    for w, (phase, mult) in enumerate(PHASE_MULTS):
        long_km = round(base_long_km * mult, 1)
        easy_km = round(base_easy_km * mult, 1)
        thresh_km = round(base_threshold_km * mult, 1)
        wk_start = start + timedelta(weeks=w)

        # In base phase: no threshold session yet — use easy on Wed.
        # In taper: no threshold either.
        wed_is_quality = phase in (Phase.build, Phase.peak)

        sessions.append(_make_easy(wk_start + timedelta(days=0), easy_km))  # Mon
        sessions.append(_make_rest(wk_start + timedelta(days=1)))  # Tue
        if wed_is_quality:
            sessions.append(_make_threshold(wk_start + timedelta(days=2), thresh_km))  # Wed quality
        else:
            sessions.append(_make_easy(wk_start + timedelta(days=2), easy_km))
        sessions.append(_make_easy(wk_start + timedelta(days=3), easy_km))  # Thu
        sessions.append(_make_easy(wk_start + timedelta(days=4), easy_km))  # Fri
        sessions.append(_make_rest(wk_start + timedelta(days=5)))  # Sat
        sessions.append(_make_long(wk_start + timedelta(days=6), long_km))  # Sun long

        # Compute target volume from the actual sessions just appended.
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
            target=TargetSpec(distance_m=10_000, time_s=40 * 60),
            projected_gain_pct=3.0,
            math_md="VDOT 49 → 50.5 over 12 weeks: ~3% gain.",
        ),
        hr_zones=HRZoneSpec(
            method=ZoneMethodHR.lthr_friel_7,
            source_values={"lthr": 170.0},
            bounds=[
                HRZoneBound(zone=z, lo_bpm=130 + z * 5, hi_bpm=130 + (z + 1) * 5, label=f"Z{z}")
                for z in range(1, 8)
            ],
            derivation_md="Friel 7-zone at LTHR 170.",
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
            derivation_md="Daniels VDOT 49.5 from recent 5K 20:30.",
        ),
        weekly_blocks=weekly_blocks,
        sessions=sessions,
        data_used=DataUsed(
            activities_window=DataUsedWindow(
                start=start - timedelta(days=180), end=start, count=72
            ),
            daily_window=DataUsedWindow(start=start - timedelta(days=180), end=start, count=180),
            vo2max_latest=49.5,
            lthr_source="garmin",
            weather_source="open-meteo",
        ),
        invariants_self_check=[
            InvariantSelfCheck(id=f"I{i:02d}", passed=True, note="") for i in range(1, 19)
        ],
        rationale_md="Periodized 80/20 plan: base→build→peak→taper.",
        coach_notes_md="No flattery; targets reflect current fitness.",
        next_review_at=NextReview(
            iso=datetime.combine(start + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc),
            trigger_hint="morning_check",
        ),
        confidence=0.85,
    )


def replace(plan: CoachResponse, **overrides: Any) -> CoachResponse:
    return plan.model_copy(update=overrides, deep=True)

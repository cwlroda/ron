"""One pass-and-fail test per invariant. ``build_valid_plan()`` is the baseline
that should pass every invariant; each test mutates it to violate exactly one.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.schemas.coach_response import (
    EnvAdjustment,
    FeasibilityAssessment,
    FeasibilityVerdict,
    Phase,
    TargetSpec,
    WorkoutType,
)
from app.science.invariants import (
    i01_build_week_progression,
    i02_cutback_every_4_weeks,
    i03_taper_monotonic_and_capped,
    i04_long_run_share,
    i05_one_rest_per_week,
    i06_no_two_consecutive_hard,
    i07_hard_share_14d,
    i08_z1_minutes_share,
    i09_quality_per_week_cap,
    i10_phase_order,
    i11_taper_length,
    i12_race_week_volume_floor,
    i13_heat_override,
    i14_readiness_fallback_present,
    i15_projected_gain_caps,
    i16_marathon_race_pace_volume,
    i17_long_run_recovery,
    i18_z3plus_share,
    summary,
    validate_plan,
)

from ._plan_factory import build_valid_plan


# ---------------------------------------------------------------------------
# Baseline: every invariant passes on the canonical valid plan.
# ---------------------------------------------------------------------------


def test_baseline_plan_passes_all_invariants() -> None:
    results = validate_plan(build_valid_plan())
    ok, msg = summary(results)
    assert ok, msg


# ---------------------------------------------------------------------------
# I01 — build week progression ≤ 1.10× prior
# ---------------------------------------------------------------------------


def test_i01_fail_on_excessive_build_jump() -> None:
    plan = build_valid_plan()
    # Force week 5 (build) volume to 200% of week 4
    base_week_4 = next(b for b in plan.weekly_blocks if b.week_index == 4).target_volume_km
    for s in plan.sessions:
        wk = (s.date_local - min(x.date_local for x in plan.sessions)).days // 7
        if wk == 5 and s.type != WorkoutType.rest:
            s.total_distance_km = (s.total_distance_km or 0) * 3.0
    # Sanity: invariant should now fail
    assert not i01_build_week_progression(plan).passed


# ---------------------------------------------------------------------------
# I02 — cutback every 4 build weeks
# ---------------------------------------------------------------------------


def test_i02_fail_when_no_cutback_in_4_build_weeks() -> None:
    """Construct a plan where every build week increases monotonically with
    no cutback for >4 build weeks."""
    plan = build_valid_plan()
    # Force phases to be build for weeks 4..10 monotonically increasing
    for b in plan.weekly_blocks:
        if 4 <= b.week_index <= 10:
            b.phase = Phase.build
    # Make week-7 NOT a cutback (set it equal to week 6)
    start = min(s.date_local for s in plan.sessions)
    by_week = {}
    for s in plan.sessions:
        wk = (s.date_local - start).days // 7
        by_week.setdefault(wk, []).append(s)
    # Force monotonic increase: weeks 4..10 multiplier 1.0, 1.04, 1.08, ... 1.24
    for w in range(4, 11):
        mult = 1.0 + (w - 4) * 0.04
        for s in by_week.get(w, []):
            if s.type != WorkoutType.rest:
                s.total_distance_km = 6.0 * mult
    assert not i02_cutback_every_4_weeks(plan).passed


# ---------------------------------------------------------------------------
# I03 — taper monotonic + race week ≤ 50% peak
# ---------------------------------------------------------------------------


def test_i03_fail_when_race_week_too_high() -> None:
    plan = build_valid_plan()
    start = min(s.date_local for s in plan.sessions)
    last_wk = max((s.date_local - start).days // 7 for s in plan.sessions)
    for s in plan.sessions:
        if (s.date_local - start).days // 7 == last_wk and s.total_distance_km:
            s.total_distance_km *= 5.0
    assert not i03_taper_monotonic_and_capped(plan).passed


# ---------------------------------------------------------------------------
# I04 — long run share
# ---------------------------------------------------------------------------


def test_i04_fail_when_long_run_too_long() -> None:
    plan = build_valid_plan()
    for s in plan.sessions:
        if s.type == WorkoutType.long:
            s.total_distance_km = 50.0  # absurd
            break
    assert not i04_long_run_share(plan).passed


# ---------------------------------------------------------------------------
# I05 — at least one rest day / week
# ---------------------------------------------------------------------------


def test_i05_fail_when_no_rest_day() -> None:
    plan = build_valid_plan()
    # Replace all rests in week 0 with easy
    start = min(s.date_local for s in plan.sessions)
    for s in plan.sessions:
        wk = (s.date_local - start).days // 7
        if wk == 0 and s.type == WorkoutType.rest:
            s.type = WorkoutType.easy
            s.total_distance_km = 4.0
            s.total_duration_s_est = 1500
    assert not i05_one_rest_per_week(plan).passed


# ---------------------------------------------------------------------------
# I06 — no two consecutive hard days
# ---------------------------------------------------------------------------


def test_i06_fail_on_back_to_back_hard() -> None:
    plan = build_valid_plan()
    # Convert the Tuesday rest of week 4 (build phase, Wed is threshold) into
    # a tempo session — that creates two consecutive hard days.
    start = min(s.date_local for s in plan.sessions)
    for s in plan.sessions:
        if (s.date_local - start).days == 4 * 7 + 1:  # Tuesday week 4
            s.type = WorkoutType.tempo
            s.fallback_if_low_readiness = s.fallback_if_low_readiness  # keep
            break
    assert not i06_no_two_consecutive_hard(plan).passed


# ---------------------------------------------------------------------------
# I07 — hard share ≤ 25% in any 14-day window
# ---------------------------------------------------------------------------


def test_i07_fail_when_too_many_hard_days() -> None:
    plan = build_valid_plan()
    # Stuff week 4 with 3 quality sessions (already 1 + add 2)
    start = min(s.date_local for s in plan.sessions)
    converted = 0
    for s in plan.sessions:
        wk = (s.date_local - start).days // 7
        if wk == 4 and s.type == WorkoutType.easy and converted < 3:
            s.type = WorkoutType.threshold
            converted += 1
    assert not i07_hard_share_14d(plan).passed


# ---------------------------------------------------------------------------
# I08 — Z1 ≥ 75% of weekly running minutes
# ---------------------------------------------------------------------------


def test_i08_fail_when_too_much_quality_minutes() -> None:
    plan = build_valid_plan()
    # Force week 0 to be 50% threshold by duration
    start = min(s.date_local for s in plan.sessions)
    for s in plan.sessions:
        wk = (s.date_local - start).days // 7
        if wk == 0 and s.type == WorkoutType.easy:
            s.type = WorkoutType.threshold
            s.total_duration_s_est = 4000
    assert not i08_z1_minutes_share(plan).passed


# ---------------------------------------------------------------------------
# I09 — ≤ 2 quality / week (3 in peak)
# ---------------------------------------------------------------------------


def test_i09_fail_when_too_many_quality_per_week() -> None:
    plan = build_valid_plan()
    start = min(s.date_local for s in plan.sessions)
    # Add 3 quality to a base week
    converted = 0
    for s in plan.sessions:
        wk = (s.date_local - start).days // 7
        if wk == 0 and s.type == WorkoutType.easy and converted < 3:
            s.type = WorkoutType.tempo
            s.fallback_if_low_readiness = s.fallback_if_low_readiness or None
            converted += 1
    # Will also fail I06 / I07; we only check I09 here
    assert not i09_quality_per_week_cap(plan).passed


# ---------------------------------------------------------------------------
# I10 — phase order
# ---------------------------------------------------------------------------


def test_i10_fail_on_backwards_phase() -> None:
    plan = build_valid_plan()
    # Insert a 'base' AFTER 'peak'
    plan.weekly_blocks[-1].phase = Phase.base
    assert not i10_phase_order(plan).passed


# ---------------------------------------------------------------------------
# I11 — taper length 1–3 weeks
# ---------------------------------------------------------------------------


def test_i11_fail_on_4_week_taper() -> None:
    plan = build_valid_plan()
    for b in plan.weekly_blocks[-4:]:
        b.phase = Phase.taper
    assert not i11_taper_length(plan).passed


# ---------------------------------------------------------------------------
# I12 — race week volume ≥ 40% of peak
# ---------------------------------------------------------------------------


def test_i12_fail_on_excessive_detrain() -> None:
    plan = build_valid_plan()
    start = min(s.date_local for s in plan.sessions)
    last_wk = max((s.date_local - start).days // 7 for s in plan.sessions)
    for s in plan.sessions:
        if (s.date_local - start).days // 7 == last_wk:
            s.total_distance_km = 0.5  # near-zero
    assert not i12_race_week_volume_floor(plan).passed


# ---------------------------------------------------------------------------
# I13 — heat override at dewpoint ≥ 21°C
# ---------------------------------------------------------------------------


def test_i13_fail_when_heat_ignored() -> None:
    plan = build_valid_plan()
    # Strip pace penalty + HR cap from a session at dewpoint 24
    plan.sessions[0].env_adjustment = EnvAdjustment(
        dewpoint_c_assumed=24.0, pace_penalty_pct=0.0, hr_cap_bpm=None
    )
    assert not i13_heat_override(plan).passed


# ---------------------------------------------------------------------------
# I14 — readiness fallback on every quality session
# ---------------------------------------------------------------------------


def test_i14_fail_when_quality_lacks_fallback() -> None:
    plan = build_valid_plan()
    for s in plan.sessions:
        if s.type == WorkoutType.threshold:
            s.fallback_if_low_readiness = None
            break
    assert not i14_readiness_fallback_present(plan).passed


# ---------------------------------------------------------------------------
# I15 — projected gain caps
# ---------------------------------------------------------------------------


def test_i15_fail_when_projected_gain_above_6_pct() -> None:
    plan = build_valid_plan()
    plan.feasibility_assessment.projected_gain_pct = 12.0
    assert not i15_projected_gain_caps(plan).passed


# ---------------------------------------------------------------------------
# I16 — marathon race-pace volume
# ---------------------------------------------------------------------------


def test_i16_fail_when_marathon_lacks_race_pace_volume() -> None:
    plan = build_valid_plan()
    plan.feasibility_assessment = FeasibilityAssessment(
        verdict=FeasibilityVerdict.realistic,
        target=TargetSpec(distance_m=42195, time_s=14400),
        projected_gain_pct=3.0,
        math_md="marathon goal",
    )
    # Plan has zero race_pace sessions; should fail
    assert not i16_marathon_race_pace_volume(plan).passed


def test_i16_pass_for_non_marathon() -> None:
    plan = build_valid_plan()
    assert i16_marathon_race_pace_volume(plan).passed


# ---------------------------------------------------------------------------
# I17 — long run ≥28 km recovery follow-up
# ---------------------------------------------------------------------------


def test_i17_fail_when_long_lacks_recovery_day() -> None:
    plan = build_valid_plan()
    # Make a Sunday long run 30km, and convert the following Monday from easy
    # to threshold (no recovery)
    sunday = next(s for s in plan.sessions if s.type == WorkoutType.long)
    sunday.total_distance_km = 30.0
    monday_after = next(
        s for s in plan.sessions if s.date_local == sunday.date_local + timedelta(days=1)
    )
    monday_after.type = WorkoutType.threshold
    assert not i17_long_run_recovery(plan).passed


# ---------------------------------------------------------------------------
# I18 — Z3+ ≤ 15% of weekly running minutes
# ---------------------------------------------------------------------------


def test_i18_fail_when_too_much_z3plus() -> None:
    plan = build_valid_plan()
    start = min(s.date_local for s in plan.sessions)
    for s in plan.sessions:
        wk = (s.date_local - start).days // 7
        if wk == 0 and s.type == WorkoutType.easy:
            s.type = WorkoutType.threshold
            s.total_duration_s_est = 5000
    assert not i18_z3plus_share(plan).passed

"""The 18 canonical plan invariants. The server enforces these against every
``CoachResponse`` the coach returns.

Each function takes the parsed ``CoachResponse`` and returns ``(passed, note)``.

Sources are cited inline. See ARCHITECTURE.md for the canonical list.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from ..schemas.coach_response import (
    CoachResponse,
    FeasibilityVerdict,
    Phase,
    Session,
    WorkoutType,
)


@dataclass(frozen=True)
class InvariantResult:
    id: str
    passed: bool
    note: str


HARD_TYPES = frozenset(
    {
        WorkoutType.threshold,
        WorkoutType.tempo,
        WorkoutType.vo2max,
        WorkoutType.intervals,
        WorkoutType.race_pace,
        WorkoutType.race,
        WorkoutType.hills,
        WorkoutType.fartlek,
    }
)
QUALITY_TYPES = HARD_TYPES  # same set; "quality" and "hard" are interchangeable


def _weekly_volume(plan: CoachResponse) -> dict[int, float]:
    """Return {week_index: total_distance_km}. Falls back to a 0 distance if a
    session lacks ``total_distance_km`` (shouldn't happen for valid plans)."""
    by_week: dict[int, float] = defaultdict(float)
    if not plan.sessions:
        return {}
    start = min(s.date_local for s in plan.sessions)
    for s in plan.sessions:
        wk = (s.date_local - start).days // 7
        by_week[wk] += s.total_distance_km or 0.0
    return dict(by_week)


def _sessions_by_week(plan: CoachResponse) -> dict[int, list[Session]]:
    if not plan.sessions:
        return {}
    start = min(s.date_local for s in plan.sessions)
    out: dict[int, list[Session]] = defaultdict(list)
    for s in plan.sessions:
        wk = (s.date_local - start).days // 7
        out[wk].append(s)
    return out


# ---------------------------------------------------------------------------
# Invariant implementations
# ---------------------------------------------------------------------------


def i01_build_week_progression(plan: CoachResponse) -> InvariantResult:
    """Build-phase week volume ≤ 1.10 × prior. (Soft cap, but enforced server-side
    as a hard rule. Buist 2008 / Outside Run reassessment of the 10% rule.)"""
    weeks = sorted(_weekly_volume(plan).items())
    by_phase = {b.week_index: b.phase for b in plan.weekly_blocks}
    for (i_prev, vol_prev), (i, vol) in zip(weeks, weeks[1:]):
        if by_phase.get(i_prev) != Phase.build or by_phase.get(i) != Phase.build:
            continue
        if vol_prev <= 0:
            continue
        if vol > vol_prev * 1.10 + 1e-6:
            return InvariantResult(
                "I01_build_week_progression",
                False,
                f"week {i} volume {vol:.1f} km exceeds 110% of week {i_prev} ({vol_prev:.1f} km).",
            )
    return InvariantResult("I01_build_week_progression", True, "")


def i02_cutback_every_4_weeks(plan: CoachResponse) -> InvariantResult:
    """A cutback (≥20% volume drop vs prior week) within every rolling 4-week
    build window."""
    weeks = sorted(_weekly_volume(plan).items())
    by_phase = {b.week_index: b.phase for b in plan.weekly_blocks}
    build_weeks = [(i, v) for i, v in weeks if by_phase.get(i) == Phase.build]
    if len(build_weeks) < 4:
        return InvariantResult("I02_cutback_every_4_weeks", True, "<4 build weeks; skipped.")
    for start in range(len(build_weeks) - 3):
        window = build_weeks[start : start + 4]
        cutback_present = any(
            v <= prev * 0.80 + 1e-6 for (_, prev), (_, v) in zip(window, window[1:])
        )
        if not cutback_present:
            return InvariantResult(
                "I02_cutback_every_4_weeks",
                False,
                f"no cutback (≥20% drop) in build weeks {window[0][0]}..{window[-1][0]}.",
            )
    return InvariantResult("I02_cutback_every_4_weeks", True, "")


def i03_taper_monotonic_and_capped(plan: CoachResponse) -> InvariantResult:
    """Taper week volumes are monotonically decreasing AND race-week ≤ 50% of peak."""
    by_phase = {b.week_index: b.phase for b in plan.weekly_blocks}
    weekly_vol = _weekly_volume(plan)
    taper_weeks = sorted(i for i, p in by_phase.items() if p == Phase.taper)
    if not taper_weeks:
        return InvariantResult("I03_taper_monotonic_and_capped", True, "no taper phase.")
    vols = [weekly_vol.get(i, 0.0) for i in taper_weeks]
    for a, b in zip(vols, vols[1:]):
        if b > a + 1e-6:
            return InvariantResult(
                "I03_taper_monotonic_and_capped",
                False,
                f"taper week vol increased from {a:.1f} → {b:.1f} km.",
            )
    peak = max(weekly_vol.values()) if weekly_vol else 0.0
    if peak > 0 and vols[-1] > peak * 0.50 + 1e-6:
        return InvariantResult(
            "I03_taper_monotonic_and_capped",
            False,
            f"race week vol {vols[-1]:.1f} km > 50% of peak {peak:.1f} km.",
        )
    return InvariantResult("I03_taper_monotonic_and_capped", True, "")


def i04_long_run_share(plan: CoachResponse) -> InvariantResult:
    """Long run ≤ 35% of weekly volume AND ≤ 2.5× average non-long run."""
    by_week = _sessions_by_week(plan)
    weekly_vol = _weekly_volume(plan)
    for wk, sessions in by_week.items():
        long_runs = [s for s in sessions if s.type == WorkoutType.long]
        if not long_runs:
            continue
        long_km = max(s.total_distance_km or 0 for s in long_runs)
        wk_vol = weekly_vol.get(wk, 0.0)
        if wk_vol > 0 and long_km > wk_vol * 0.35 + 1e-6:
            return InvariantResult(
                "I04_long_run_share",
                False,
                f"week {wk}: long run {long_km:.1f} km > 35% of {wk_vol:.1f} km.",
            )
        non_long = [s for s in sessions if s.type != WorkoutType.long and s.type != WorkoutType.rest]
        easy_avg = (
            sum(s.total_distance_km or 0 for s in non_long) / len(non_long) if non_long else 0
        )
        if easy_avg > 0 and long_km > easy_avg * 2.5 + 1e-6:
            return InvariantResult(
                "I04_long_run_share",
                False,
                f"week {wk}: long run {long_km:.1f} km > 2.5× avg non-long ({easy_avg:.1f} km).",
            )
    return InvariantResult("I04_long_run_share", True, "")


def i05_one_rest_per_week(plan: CoachResponse) -> InvariantResult:
    """At least one full rest day per 7-day window. Strides + recovery don't count."""
    by_week = _sessions_by_week(plan)
    for wk, sessions in by_week.items():
        # Count distinct date_local that have a non-rest session
        active_days = {s.date_local for s in sessions if s.type != WorkoutType.rest}
        if len(active_days) >= 7:
            return InvariantResult(
                "I05_one_rest_per_week",
                False,
                f"week {wk}: no rest day (active on all {len(active_days)} days).",
            )
    return InvariantResult("I05_one_rest_per_week", True, "")


def i06_no_two_consecutive_hard(plan: CoachResponse) -> InvariantResult:
    sessions = sorted(plan.sessions, key=lambda s: s.date_local)
    for prev, cur in zip(sessions, sessions[1:]):
        if (cur.date_local - prev.date_local) != timedelta(days=1):
            continue
        if prev.type in HARD_TYPES and cur.type in HARD_TYPES:
            return InvariantResult(
                "I06_no_two_consecutive_hard",
                False,
                f"consecutive hard days: {prev.date_local} ({prev.type.value}) → {cur.date_local} ({cur.type.value}).",
            )
    return InvariantResult("I06_no_two_consecutive_hard", True, "")


def i07_hard_share_14d(plan: CoachResponse) -> InvariantResult:
    """Hard sessions ≤ 25% of all sessions over any rolling 14-day window."""
    sessions = sorted(plan.sessions, key=lambda s: s.date_local)
    for i, anchor in enumerate(sessions):
        window_end = anchor.date_local + timedelta(days=14)
        window = [s for s in sessions[i:] if s.date_local <= window_end]
        if len(window) < 4:
            continue
        hard = sum(1 for s in window if s.type in HARD_TYPES)
        if hard / len(window) > 0.25 + 1e-6:
            return InvariantResult(
                "I07_hard_share_14d",
                False,
                f"window {anchor.date_local}..{window_end}: {hard}/{len(window)} hard.",
            )
    return InvariantResult("I07_hard_share_14d", True, "")


def i08_z1_minutes_share(plan: CoachResponse) -> InvariantResult:
    """≥75% of weekly running minutes in Z1 (easy / recovery / long).

    Approximated via session type: easy + long + recovery + rest count as Z1.
    Reasonable for plans where session types are correctly labelled. Seiler 80/20.
    """
    by_week = _sessions_by_week(plan)
    for wk, sessions in by_week.items():
        total_s = sum(s.total_duration_s_est or 0 for s in sessions)
        if total_s <= 0:
            continue
        easy_s = sum(
            s.total_duration_s_est or 0
            for s in sessions
            if s.type in {WorkoutType.easy, WorkoutType.long, WorkoutType.recovery}
        )
        if easy_s / total_s < 0.75 - 1e-6:
            return InvariantResult(
                "I08_z1_minutes_share",
                False,
                f"week {wk}: only {easy_s/total_s*100:.0f}% Z1 minutes (need ≥75%).",
            )
    return InvariantResult("I08_z1_minutes_share", True, "")


def i09_quality_per_week_cap(plan: CoachResponse) -> InvariantResult:
    """≤2 quality sessions per week; allow 3 in peak weeks."""
    by_week = _sessions_by_week(plan)
    by_phase = {b.week_index: b.phase for b in plan.weekly_blocks}
    for wk, sessions in by_week.items():
        cap = 3 if by_phase.get(wk) == Phase.peak else 2
        quality = sum(1 for s in sessions if s.type in QUALITY_TYPES)
        if quality > cap:
            return InvariantResult(
                "I09_quality_per_week_cap",
                False,
                f"week {wk}: {quality} quality sessions (cap {cap}).",
            )
    return InvariantResult("I09_quality_per_week_cap", True, "")


def i10_phase_order(plan: CoachResponse) -> InvariantResult:
    """Phase order: Base → Build → Peak → Taper. Each may be 0+ weeks; no
    backwards transitions."""
    order = {Phase.base: 0, Phase.build: 1, Phase.peak: 2, Phase.taper: 3}
    blocks = sorted(plan.weekly_blocks, key=lambda b: b.week_index)
    last = -1
    for b in blocks:
        cur = order[b.phase]
        if cur < last:
            return InvariantResult(
                "I10_phase_order",
                False,
                f"week {b.week_index} phase {b.phase.value} regresses (prior was higher).",
            )
        last = cur
    return InvariantResult("I10_phase_order", True, "")


def i11_taper_length(plan: CoachResponse) -> InvariantResult:
    """Taper duration 10–21 days (1.5–3 weeks). Fast-decay taper per Frontiers 2021."""
    taper_weeks = sum(1 for b in plan.weekly_blocks if b.phase == Phase.taper)
    if taper_weeks == 0:
        return InvariantResult("I11_taper_length", True, "no taper.")
    if not (1 <= taper_weeks <= 3):
        return InvariantResult(
            "I11_taper_length", False, f"taper is {taper_weeks} weeks (need 1–3)."
        )
    return InvariantResult("I11_taper_length", True, "")


def i12_race_week_volume_floor(plan: CoachResponse) -> InvariantResult:
    """Race week ≥ 40% of peak (avoids excessive detraining)."""
    by_phase = {b.week_index: b.phase for b in plan.weekly_blocks}
    weekly = _weekly_volume(plan)
    if not any(p == Phase.taper for p in by_phase.values()):
        return InvariantResult("I12_race_week_volume_floor", True, "no taper.")
    peak = max(weekly.values()) if weekly else 0.0
    race_wk = max(i for i, p in by_phase.items() if p == Phase.taper)
    race_vol = weekly.get(race_wk, 0.0)
    if peak > 0 and race_vol < peak * 0.40 - 1e-6:
        return InvariantResult(
            "I12_race_week_volume_floor",
            False,
            f"race week {race_vol:.1f} km < 40% of peak {peak:.1f} km.",
        )
    return InvariantResult("I12_race_week_volume_floor", True, "")


def i13_heat_override(plan: CoachResponse) -> InvariantResult:
    """If a session's env_adjustment.dewpoint_c_assumed ≥ 21 °C, the plan must
    apply EITHER a non-zero pace_penalty_pct OR an HR cap."""
    for s in plan.sessions:
        env = s.env_adjustment
        dp = env.dewpoint_c_assumed
        if dp is None or dp < 21:
            continue
        if env.pace_penalty_pct <= 0 and env.hr_cap_bpm is None:
            return InvariantResult(
                "I13_heat_override",
                False,
                f"{s.date_local}: dewpoint {dp:.1f}°C but no pace penalty / HR cap applied.",
            )
    return InvariantResult("I13_heat_override", True, "")


def i14_readiness_fallback_present(plan: CoachResponse) -> InvariantResult:
    """Every quality session must specify a fallback_if_low_readiness."""
    for s in plan.sessions:
        if s.type in QUALITY_TYPES and s.fallback_if_low_readiness is None:
            return InvariantResult(
                "I14_readiness_fallback_present",
                False,
                f"{s.date_local}: quality session ({s.type.value}) missing fallback_if_low_readiness.",
            )
    return InvariantResult("I14_readiness_fallback_present", True, "")


def i15_projected_gain_caps(plan: CoachResponse) -> InvariantResult:
    """Projected VO2max gain ≤ 6% (trained) / ≤ 15% (novice).

    Without a "novice" flag in the response, enforce the trained-runner cap.
    """
    p = plan.feasibility_assessment.projected_gain_pct
    if p > 6.0 + 1e-6:
        return InvariantResult(
            "I15_projected_gain_caps",
            False,
            f"projected gain {p:.1f}% exceeds 6% (trained-runner cap).",
        )
    return InvariantResult("I15_projected_gain_caps", True, "")


def i16_marathon_race_pace_volume(plan: CoachResponse) -> InvariantResult:
    """For marathon-distance plans, ≥3 race-pace sessions of ≥8 km in the last 6 weeks."""
    target_m = plan.feasibility_assessment.target.distance_m or 0.0
    if abs(target_m - 42195.0) > 200:
        return InvariantResult("I16_marathon_race_pace_volume", True, "not a marathon plan.")
    if not plan.sessions:
        return InvariantResult("I16_marathon_race_pace_volume", True, "no sessions.")
    last_date = max(s.date_local for s in plan.sessions)
    cutoff = last_date - timedelta(weeks=6)
    rp_long = [
        s
        for s in plan.sessions
        if s.type == WorkoutType.race_pace
        and s.date_local >= cutoff
        and (s.total_distance_km or 0) >= 8.0
    ]
    if len(rp_long) < 3:
        return InvariantResult(
            "I16_marathon_race_pace_volume",
            False,
            f"only {len(rp_long)} race-pace ≥8 km sessions in last 6 weeks (need 3).",
        )
    return InvariantResult("I16_marathon_race_pace_volume", True, "")


def i17_long_run_recovery(plan: CoachResponse) -> InvariantResult:
    """Long run ≥28 km is followed by a recovery/rest/easy day within 24h."""
    sessions = sorted(plan.sessions, key=lambda s: s.date_local)
    for i, s in enumerate(sessions):
        if s.type != WorkoutType.long or (s.total_distance_km or 0) < 28.0:
            continue
        next_day = s.date_local + timedelta(days=1)
        next_session = next((x for x in sessions[i + 1 :] if x.date_local == next_day), None)
        if next_session is None or next_session.type not in {
            WorkoutType.recovery,
            WorkoutType.rest,
            WorkoutType.easy,
        }:
            return InvariantResult(
                "I17_long_run_recovery",
                False,
                f"long run {s.date_local} ({s.total_distance_km:.1f} km) not followed by a recovery day.",
            )
    return InvariantResult("I17_long_run_recovery", True, "")


def i18_z3plus_share(plan: CoachResponse) -> InvariantResult:
    """≤15% of weekly running time in Z3+ (threshold or harder)."""
    by_week = _sessions_by_week(plan)
    for wk, sessions in by_week.items():
        total_s = sum(s.total_duration_s_est or 0 for s in sessions)
        if total_s <= 0:
            continue
        z3plus_s = sum(s.intensity_minutes_z3plus or 0 for s in sessions) * 60.0
        # If the model didn't fill in intensity_minutes_z3plus, fall back to a
        # session-type estimate: count threshold/tempo/vo2max/intervals duration.
        if z3plus_s == 0:
            z3plus_s = sum(
                s.total_duration_s_est or 0
                for s in sessions
                if s.type
                in {
                    WorkoutType.threshold,
                    WorkoutType.tempo,
                    WorkoutType.vo2max,
                    WorkoutType.intervals,
                }
            )
        if z3plus_s / total_s > 0.15 + 1e-6:
            return InvariantResult(
                "I18_z3plus_share",
                False,
                f"week {wk}: Z3+ minutes share {z3plus_s/total_s*100:.0f}% > 15%.",
            )
    return InvariantResult("I18_z3plus_share", True, "")


# ---------------------------------------------------------------------------
# Aggregator
# ---------------------------------------------------------------------------


ALL_INVARIANTS: tuple[Callable[[CoachResponse], InvariantResult], ...] = (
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
)


def validate_plan(plan: CoachResponse) -> list[InvariantResult]:
    return [fn(plan) for fn in ALL_INVARIANTS]


def summary(results: list[InvariantResult]) -> tuple[bool, str]:
    failed = [r for r in results if not r.passed]
    if not failed:
        return True, "all invariants passed"
    notes = "\n".join(f"- {r.id}: {r.note}" for r in failed)
    return False, f"{len(failed)}/{len(results)} invariants failed:\n{notes}"


def reject_if_feasibility_lies(plan: CoachResponse) -> InvariantResult:
    """Sanity gate: if the coach claims realistic verdict but the projected gain
    > 6%, the verdict is internally inconsistent."""
    fa = plan.feasibility_assessment
    if fa.verdict == FeasibilityVerdict.realistic and fa.projected_gain_pct > 6.0:
        return InvariantResult(
            "I00_feasibility_consistency",
            False,
            f"verdict=realistic but projected_gain {fa.projected_gain_pct:.1f}% > 6%.",
        )
    return InvariantResult("I00_feasibility_consistency", True, "")

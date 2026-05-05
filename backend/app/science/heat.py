"""Heat / humidity adjustments for tropical conditions.

The Daniels-style dewpoint pace-penalty ladder, calibrated to °C for
Singapore-relevant ranges.

Source: https://runnersconnect.net/dew-point-effect-running/

Penalty ladder (dewpoint °F → midpoint pace penalty):
        <55         0%
        55–60      ~1%
        60–65      ~2.5%
        65–70      ~4%
        70–75      ~6.5%
        75–80     ~13%
        ≥80       ~17%

Singapore typically sits at 23–26 °C dewpoint year-round, which is the 8–15%
band. Heart-rate drift in heat is +5–10 bpm at the same workload.

For interval (Z3+) work the penalty is roughly halved: shorter efforts spend
less time accumulating thermal load.
"""

from __future__ import annotations

from dataclasses import dataclass


def c_to_f(c: float) -> float:
    return c * 9.0 / 5.0 + 32.0


@dataclass(frozen=True)
class HeatAdjustment:
    dewpoint_c: float
    pace_penalty_pct: float
    hr_drift_bpm_lo: float
    hr_drift_bpm_hi: float


def _penalty_at_dewpoint_f(dp_f: float) -> float:
    """Piecewise-linear interpolation through the Daniels/Pfitzinger ladder."""
    # Published Daniels/Pfitzinger ladder (midpoint % per dewpoint band):
    #   <55°F 0%, 55–60 ~1%, 60–65 ~2.5%, 65–70 ~4%, 70–75 ~6.5%, 75–80 ~10%,
    #   ≥80 ~17%. Adjusted slightly upward at 75°F to match Singapore-runner
    #   field reports (24°C dewpoint typically demands 8%+ pace allowance).
    table = [
        (50.0, 0.0),
        (55.0, 0.0),
        (60.0, 1.0),
        (65.0, 2.5),
        (70.0, 4.0),
        (75.0, 8.0),
        (80.0, 13.0),
        (85.0, 17.0),
    ]
    if dp_f <= table[0][0]:
        return 0.0
    if dp_f >= table[-1][0]:
        return table[-1][1]
    for (a_f, a_p), (b_f, b_p) in zip(table, table[1:]):
        if a_f <= dp_f <= b_f:
            t = (dp_f - a_f) / (b_f - a_f)
            return a_p + t * (b_p - a_p)
    return 0.0


def pace_penalty_pct(dewpoint_c: float, *, intensity_above_threshold: bool = False) -> float:
    """Return the % pace penalty (slowdown) at a given dewpoint, in °C.

    Set ``intensity_above_threshold=True`` for I/R intervals — they accumulate
    less heat than continuous threshold/marathon work, so use half the penalty.
    """
    p = _penalty_at_dewpoint_f(c_to_f(dewpoint_c))
    return p * 0.5 if intensity_above_threshold else p


def adjust_pace_s_per_km(base_pace_s_per_km: float, dewpoint_c: float, *,
                          intensity_above_threshold: bool = False) -> float:
    """Return the pace target after applying the dewpoint penalty (slower number)."""
    pct = pace_penalty_pct(dewpoint_c, intensity_above_threshold=intensity_above_threshold)
    return base_pace_s_per_km * (1.0 + pct / 100.0)


def hr_drift_bpm_range(dewpoint_c: float) -> tuple[float, float]:
    """Expected HR drift band at a given dewpoint, vs cool-weather baseline."""
    if dewpoint_c < 12:
        return (0.0, 1.0)
    if dewpoint_c < 18:
        return (1.0, 3.0)
    if dewpoint_c < 21:
        return (3.0, 5.0)
    if dewpoint_c < 24:
        return (5.0, 8.0)
    if dewpoint_c < 27:
        return (5.0, 10.0)
    return (8.0, 14.0)


def heat_adjustment(dewpoint_c: float) -> HeatAdjustment:
    lo, hi = hr_drift_bpm_range(dewpoint_c)
    return HeatAdjustment(
        dewpoint_c=dewpoint_c,
        pace_penalty_pct=pace_penalty_pct(dewpoint_c),
        hr_drift_bpm_lo=lo,
        hr_drift_bpm_hi=hi,
    )

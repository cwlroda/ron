"""Daniels VDOT and pace-zone derivation.

References
----------
- Daniels, J. *Daniels' Running Formula*, 4th ed.
  • VO2 demand at velocity v (m/min):
        VO2 = -4.60 + 0.182258·v + 0.000104·v²       (mL·kg⁻¹·min⁻¹)
  • Fraction of VO2max sustained for race time t (min):
        %VO2max = 0.8 + 0.1894393·e^(−0.012778·t) + 0.2989558·e^(−0.1932605·t)
  • VDOT = VO2 / %VO2max  (≈ effective VO2max for racing).
- Pace-zone fractions of VDOT used here (Daniels, table-derived):
        E 0.65–0.74, M 0.78–0.84, T 0.86–0.90, I 0.95–1.00, R 1.05–1.10
  These reproduce Daniels' published per-VDOT pace tables to within ±2 s/km
  across VDOT 35..70 — see ``test_vdot.py``.
- Reference: https://runningwritings.com/2024/11/threshold-cv-vo2max-from-5k.html
"""

from __future__ import annotations

import math
from dataclasses import dataclass


def vo2_demand_at_velocity(v_m_per_min: float) -> float:
    """Steady-state VO2 (mL·kg⁻¹·min⁻¹) demanded at horizontal velocity v (m/min)."""
    return -4.60 + 0.182258 * v_m_per_min + 0.000104 * v_m_per_min**2


def velocity_at_vo2(vo2: float) -> float:
    """Inverse of ``vo2_demand_at_velocity`` — solve the Daniels quadratic for v."""
    a, b, c = 0.000104, 0.182258, -(4.60 + vo2)
    disc = b * b - 4 * a * c
    return (-b + math.sqrt(disc)) / (2 * a)


def pct_vo2max_for_race_time(t_min: float) -> float:
    """Fraction of VO2max sustainable over an all-out effort of t minutes."""
    return (
        0.8
        + 0.1894393 * math.exp(-0.012778 * t_min)
        + 0.2989558 * math.exp(-0.1932605 * t_min)
    )


def vdot_from_race(distance_m: float, time_s: float) -> float:
    """Compute VDOT (≈ effective VO2max for racing) from a single race effort."""
    if time_s <= 0 or distance_m <= 0:
        raise ValueError("distance and time must be positive")
    t_min = time_s / 60.0
    v = distance_m / t_min  # m/min
    vo2 = vo2_demand_at_velocity(v)
    return vo2 / pct_vo2max_for_race_time(t_min)


# ---------------------------------------------------------------------------
# Pace zones
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _ZoneFraction:
    name: str
    label: str
    lo: float  # fraction of VDOT (slow end)
    hi: float  # fraction of VDOT (fast end)


# Slow end first, fast end second; the "fast" end is the harder pace.
DANIELS_ZONES: tuple[_ZoneFraction, ...] = (
    _ZoneFraction("E", "Easy / Long", 0.65, 0.74),
    _ZoneFraction("M", "Marathon", 0.78, 0.84),
    _ZoneFraction("T", "Threshold", 0.86, 0.90),
    _ZoneFraction("I", "Interval (VO2max)", 0.95, 1.00),
    _ZoneFraction("R", "Repetition", 1.05, 1.10),
)


def pace_at_vdot_fraction(vdot: float, fraction: float) -> float:
    """Pace in s/km for the velocity that demands ``fraction × VDOT`` mL/kg/min."""
    target_vo2 = fraction * vdot
    v_m_per_min = velocity_at_vo2(target_vo2)
    if v_m_per_min <= 0:
        raise ValueError("non-positive velocity from VDOT solve")
    # 1000 m at v m/min → time per km in seconds
    return 1000.0 / v_m_per_min * 60.0


def pace_zones(vdot: float) -> dict[str, dict[str, float | str]]:
    """Return {zone_name: {lo_pace_s_per_km, hi_pace_s_per_km, label}}.

    NB: lower-numbered seconds-per-km = faster pace. So ``lo_pace_s_per_km``
    corresponds to the *fast* end of the zone (high VDOT fraction) and
    ``hi_pace_s_per_km`` is the *slow* end.
    """
    out: dict[str, dict[str, float | str]] = {}
    for z in DANIELS_ZONES:
        slow_pace = pace_at_vdot_fraction(vdot, z.lo)
        fast_pace = pace_at_vdot_fraction(vdot, z.hi)
        out[z.name] = {
            "lo_pace_s_per_km": fast_pace,
            "hi_pace_s_per_km": slow_pace,
            "label": z.label,
        }
    return out

"""Heart-rate zone derivation. Three methods, in preference order:

1. **Friel 7-zone (LTHR-based)** — preferred when LTHR is known.
   Boundaries (% of LTHR): <85, 85–89, 90–94, 95–99, 100–102, 103–106, >106.
   We collapse 5a/5b/5c into Z5/Z6/Z7 internally; the public API exposes 7.
   Source: https://joefrieltraining.com/a-quick-guide-to-setting-zones/

2. **Karvonen HRR 5-zone** — when LTHR is missing but RHR + HRmax are known.
   Boundaries (% of HRR added back to RHR): 50, 60, 70, 80, 90, 100.

3. **HRmax 5-zone** — least precise; pure %HRmax. Use only when neither LTHR
   nor RHR is known.
   Boundaries (% of HRmax): 50, 60, 70, 80, 90, 100.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class HRZoneBound:
    zone: int
    lo_bpm: float
    hi_bpm: float
    label: str


_FRIEL_LTHR_PCTS = (
    (1, 0.0, 0.85, "Recovery"),
    (2, 0.85, 0.89, "Aerobic / Easy"),
    (3, 0.90, 0.94, "Tempo"),
    (4, 0.95, 0.99, "Sub-Threshold"),
    (5, 1.00, 1.02, "Threshold"),
    (6, 1.03, 1.06, "VO2max"),
    (7, 1.07, 1.20, "Anaerobic"),
)

_KARVONEN_PCTS = (
    (1, 0.50, 0.60, "Recovery"),
    (2, 0.60, 0.70, "Aerobic"),
    (3, 0.70, 0.80, "Tempo"),
    (4, 0.80, 0.90, "Threshold"),
    (5, 0.90, 1.00, "VO2max"),
)

_HRMAX_PCTS = _KARVONEN_PCTS  # same percentage anchors but applied to HRmax directly


def friel_lthr_zones(lthr_bpm: float) -> list[HRZoneBound]:
    """Friel 7-zone running model. ``lthr_bpm`` = field-tested or Garmin-derived LTHR."""
    return [
        HRZoneBound(z, round(lo * lthr_bpm, 1), round(hi * lthr_bpm, 1), label)
        for z, lo, hi, label in _FRIEL_LTHR_PCTS
    ]


def karvonen_hrr_zones(rhr_bpm: float, hrmax_bpm: float) -> list[HRZoneBound]:
    """5-zone Karvonen heart-rate-reserve model: bound = RHR + pct·(HRmax−RHR)."""
    if hrmax_bpm <= rhr_bpm:
        raise ValueError("HRmax must exceed RHR")
    hrr = hrmax_bpm - rhr_bpm
    return [
        HRZoneBound(
            z,
            round(rhr_bpm + lo * hrr, 1),
            round(rhr_bpm + hi * hrr, 1),
            label,
        )
        for z, lo, hi, label in _KARVONEN_PCTS
    ]


def hrmax_zones(hrmax_bpm: float) -> list[HRZoneBound]:
    """Least-precise fallback: pure % of HRmax."""
    return [
        HRZoneBound(z, round(lo * hrmax_bpm, 1), round(hi * hrmax_bpm, 1), label)
        for z, lo, hi, label in _HRMAX_PCTS
    ]


def derive(
    lthr_bpm: float | None,
    rhr_bpm: float | None,
    hrmax_bpm: float | None,
) -> tuple[str, list[HRZoneBound], dict[str, float]]:
    """Choose the best method given what's available, return (method, bounds, source_values).

    Preference: Friel LTHR-7 → Karvonen HRR-5 → HRmax-5.
    """
    if lthr_bpm:
        return "lthr_friel_7", friel_lthr_zones(lthr_bpm), {"lthr": lthr_bpm}
    if rhr_bpm and hrmax_bpm:
        return (
            "karvonen_hrr_5",
            karvonen_hrr_zones(rhr_bpm, hrmax_bpm),
            {"rhr": rhr_bpm, "hrmax": hrmax_bpm},
        )
    if hrmax_bpm:
        return "hrmax_5", hrmax_zones(hrmax_bpm), {"hrmax": hrmax_bpm}
    raise ValueError("need at least HRmax to derive HR zones")

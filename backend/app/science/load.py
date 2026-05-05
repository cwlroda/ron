"""Training-load metrics: TRIMP / CTL / ATL / TSB.

Garmin's MCP doesn't expose CTL/ATL/TSB directly, so we derive them locally
from per-activity TRIMP.

References
----------
- Banister, E.W. (1991). Modeling elite athletic performance. — TRIMP.
- TrainingPeaks PMC: CTL = 42d EWMA of daily TRIMP, ATL = 7d EWMA, TSB = CTL − ATL.
- Morton, R.H., Fitz-Clarke, J.R., Banister, E.W. (1990). Modeling human performance.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date as Date
from datetime import timedelta


def trimp(
    duration_s: float,
    avg_hr: float | None,
    rhr: float = 50.0,
    hrmax: float = 190.0,
    *,
    male: bool = True,
) -> float:
    """Banister TRIMP. Returns 0 when avg_hr is missing.

    HR_ratio = (HR_avg − RHR) / (HRmax − RHR)
    y        = 0.64 · e^(1.92·HR_ratio)        (males; 0.86·e^(1.67·r) females)
    TRIMP    = duration_min · HR_ratio · y
    """
    if avg_hr is None or duration_s <= 0:
        return 0.0
    hrr = (avg_hr - rhr) / max(hrmax - rhr, 1.0)
    hrr = max(0.0, min(hrr, 1.5))
    y = (0.64 if male else 0.86) * math.exp((1.92 if male else 1.67) * hrr)
    return (duration_s / 60.0) * hrr * y


@dataclass(frozen=True)
class LoadPoint:
    date: Date
    ctl: float
    atl: float
    tsb: float


def ewma_load(
    daily_trimp: dict[Date, float],
    *,
    ctl_days: int = 42,
    atl_days: int = 7,
    seed_ctl: float = 0.0,
    seed_atl: float = 0.0,
) -> list[LoadPoint]:
    """Compute CTL/ATL/TSB for every date in [min, max] of ``daily_trimp``.

    Standard exponential time-constant decay:
        ctl_today = ctl_yesterday + (trimp_today − ctl_yesterday) / 42
        atl_today = atl_yesterday + (trimp_today − atl_yesterday) / 7
    """
    if not daily_trimp:
        return []

    start = min(daily_trimp.keys())
    end = max(daily_trimp.keys())
    out: list[LoadPoint] = []
    ctl = seed_ctl
    atl = seed_atl
    d = start
    while d <= end:
        t = daily_trimp.get(d, 0.0)
        ctl = ctl + (t - ctl) / ctl_days
        atl = atl + (t - atl) / atl_days
        out.append(LoadPoint(date=d, ctl=ctl, atl=atl, tsb=ctl - atl))
        d += timedelta(days=1)
    return out


def daily_trimp_from_activities(
    activities: Iterable[tuple[Date, float, float | None]],
    rhr: float = 50.0,
    hrmax: float = 190.0,
) -> dict[Date, float]:
    """``activities`` yields ``(date, duration_s, avg_hr)``."""
    out: dict[Date, float] = {}
    for d, dur, hr in activities:
        out[d] = out.get(d, 0.0) + trimp(dur, hr, rhr=rhr, hrmax=hrmax)
    return out

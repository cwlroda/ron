"""Two-parameter critical speed model.

For 2–3 maximal efforts (distance d_i covered in time t_i), CS and D′ are the
solution to a linear regression of distance on time:

        d_i = CS · t_i + D′

CS is the asymptotic sustainable speed (m/s); D′ is the finite anaerobic
"distance reserve" (m) that can be expended above CS.

References
----------
- Hill, D.W. (1993). The critical power concept. Sports Medicine.
- Jones, A.M., Vanhatalo, A. (2017). The 'critical power' concept. Sports Medicine.
- https://runningwritings.com/2024/01/critical-speed-guide-for-runners.html
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class CSResult:
    cs_mps: float
    d_prime_m: float


def fit_cs(efforts: Iterable[tuple[float, float]]) -> CSResult:
    """Linear regression of distance on time across 2–3 max efforts.

    ``efforts`` is an iterable of ``(distance_m, time_s)``. Each pair must be
    a maximal-or-near-maximal effort, ideally in the 3–20 minute range.
    """
    pairs = list(efforts)
    if len(pairs) < 2:
        raise ValueError("need at least 2 efforts to fit critical speed")

    n = len(pairs)
    sum_t = sum(t for _, t in pairs)
    sum_d = sum(d for d, _ in pairs)
    sum_tt = sum(t * t for _, t in pairs)
    sum_td = sum(t * d for d, t in pairs)

    denom = n * sum_tt - sum_t * sum_t
    if denom == 0:
        raise ValueError("efforts are collinear in time")

    cs = (n * sum_td - sum_t * sum_d) / denom
    d_prime = (sum_d - cs * sum_t) / n
    return CSResult(cs_mps=cs, d_prime_m=d_prime)


def threshold_pace_from_cs(cs_mps: float) -> float:
    """T pace ≈ CS − 3–4%. Returns s/km. Uses the midpoint (3.5%)."""
    return 1000.0 / (cs_mps * 0.965)


def vo2max_pace_from_cs(cs_mps: float) -> float:
    """I pace ≈ CS + 3–4%. Returns s/km. Uses the midpoint (3.5%)."""
    return 1000.0 / (cs_mps * 1.035)

"""VDOT + pace-zone derivation tests, anchored to Daniels' published tables."""

from __future__ import annotations

import pytest

from app.science.vdot import (
    pace_at_vdot_fraction,
    pace_zones,
    vdot_from_race,
    vo2_demand_at_velocity,
)


def test_vdot_from_5k_2000() -> None:
    """5K in 20:00 → VDOT ≈ 49.81 (Daniels' table)."""
    vdot = vdot_from_race(5000, 20 * 60)
    assert 49.6 <= vdot <= 50.0


def test_vdot_from_10k_4000() -> None:
    """10K in 40:00 → VDOT ≈ 51 (Daniels' formula; published table varies ±1)."""
    vdot = vdot_from_race(10_000, 40 * 60)
    assert 50.0 <= vdot <= 53.0


def test_vdot_from_marathon_03h00() -> None:
    """Marathon in 3:00:00 → VDOT in the low-50s (Daniels' formula)."""
    vdot = vdot_from_race(42_195, 3 * 3600)
    assert 50.0 <= vdot <= 56.0


def test_vo2_demand_inverse_consistency() -> None:
    """Round-trip the VO2 ↔ velocity relationship."""
    from app.science.vdot import velocity_at_vo2

    for v in (180.0, 220.0, 260.0, 300.0):
        assert abs(velocity_at_vo2(vo2_demand_at_velocity(v)) - v) < 1e-3


@pytest.mark.parametrize(
    "vdot,zone,expected_pace_s_per_km",
    [
        # Daniels' VDOT 50 published paces (mid-range):
        # E ≈ 4:58–5:33 (lo=fast=298, hi=slow=333), midpoint ~5:15 = 315
        # M ≈ 4:30 = 270
        # T ≈ 4:14 = 254
        # I ≈ 3:51 = 231
        # R ≈ 3:35 = 215
        (50.0, "M", 270.0),
        (50.0, "T", 254.0),
        (50.0, "I", 231.0),
    ],
)
def test_pace_zones_match_daniels_within_5_s(vdot, zone, expected_pace_s_per_km) -> None:
    z = pace_zones(vdot)[zone]
    midpoint = (z["lo_pace_s_per_km"] + z["hi_pace_s_per_km"]) / 2
    assert abs(midpoint - expected_pace_s_per_km) <= 5.0, (
        f"zone {zone} midpoint {midpoint:.1f} s/km vs Daniels {expected_pace_s_per_km}"
    )


def test_pace_at_vdot_fraction_threshold_88pct() -> None:
    """Daniels' T pace is the velocity that demands 88% of VDOT."""
    p = pace_at_vdot_fraction(50.0, 0.88)
    assert abs(p - 254.0) <= 3.0  # within 3 s/km of Daniels' published 4:14


def test_pace_zones_strictly_ordered() -> None:
    """Faster pace → lower s/km. E (slowest) > M > T > I > R."""
    zones = pace_zones(50.0)
    medians = {
        z: (zones[z]["lo_pace_s_per_km"] + zones[z]["hi_pace_s_per_km"]) / 2 for z in "EMTIR"
    }
    assert medians["E"] > medians["M"] > medians["T"] > medians["I"] > medians["R"]

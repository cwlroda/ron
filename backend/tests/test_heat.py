"""Heat / dewpoint adjustment tests."""

from __future__ import annotations

import pytest

from app.science.heat import (
    adjust_pace_s_per_km,
    hr_drift_bpm_range,
    pace_penalty_pct,
)


@pytest.mark.parametrize(
    "dewpoint_c,band_lo,band_hi",
    [
        (10.0, 0.0, 0.5),  # cool
        (14.0, 0.0, 1.5),  # ~57°F → very mild
        (18.0, 1.0, 3.5),  # ~64°F → ~2.5%
        (21.0, 2.5, 4.5),  # ~70°F → ~4%
        (24.0, 7.0, 13.0),  # ~75°F → ~8-12% (Singapore typical)
        (26.0, 10.0, 16.0),  # ~79°F → mid-teens
    ],
)
def test_dewpoint_pace_penalty_band(dewpoint_c: float, band_lo: float, band_hi: float) -> None:
    p = pace_penalty_pct(dewpoint_c)
    assert band_lo <= p <= band_hi, f"dewpoint {dewpoint_c}°C → {p:.1f}% (need {band_lo}-{band_hi})"


def test_adjust_pace_slows_pace_in_heat() -> None:
    base = 270.0  # 4:30/km marathon pace
    adjusted = adjust_pace_s_per_km(base, dewpoint_c=24.0)
    assert adjusted > base
    # 4:30 + 8% ≈ 4:51 (291 s); 4:30 + 12% ≈ 5:02 (302 s)
    assert 285 <= adjusted <= 310


def test_intervals_get_half_penalty() -> None:
    base = 230.0
    full = adjust_pace_s_per_km(base, 24.0)
    interval = adjust_pace_s_per_km(base, 24.0, intensity_above_threshold=True)
    assert (interval - base) < (full - base)


def test_hr_drift_band_at_singapore_dewpoint() -> None:
    lo, hi = hr_drift_bpm_range(24.0)
    assert lo >= 5
    assert hi <= 12


def test_hr_drift_band_in_cool_conditions() -> None:
    lo, hi = hr_drift_bpm_range(8.0)
    assert lo == 0.0
    assert hi <= 2.0

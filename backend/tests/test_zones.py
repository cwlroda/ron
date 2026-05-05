"""HR zone derivation tests."""

from __future__ import annotations

import pytest

from app.science.zones import (
    derive,
    friel_lthr_zones,
    hrmax_zones,
    karvonen_hrr_zones,
)


def test_friel_lthr_zones_at_lthr_170() -> None:
    """Friel 7-zone, LTHR=170. Boundaries from joefrieltraining.com."""
    bounds = friel_lthr_zones(170.0)
    assert len(bounds) == 7
    # Z1 cap = 0.85 * 170 = 144.5
    assert bounds[0].hi_bpm == pytest.approx(144.5, abs=0.5)
    # Z4 = 95-99% → 161.5–168.3
    assert bounds[3].lo_bpm == pytest.approx(161.5, abs=0.5)
    assert bounds[3].hi_bpm == pytest.approx(168.3, abs=0.5)
    # Z5 = 100-102% → 170.0–173.4
    assert bounds[4].lo_bpm == pytest.approx(170.0, abs=0.5)
    # Zones non-overlapping & monotonic
    for a, b in zip(bounds, bounds[1:]):
        assert a.hi_bpm <= b.lo_bpm + 0.5


def test_karvonen_hrr_zones_at_rhr_50_hrmax_190() -> None:
    """Karvonen 5-zone, RHR=50, HRmax=190 → HRR=140."""
    bounds = karvonen_hrr_zones(50.0, 190.0)
    assert len(bounds) == 5
    # Z1 = 50-60% HRR + RHR = 50+70 to 50+84 = 120-134
    assert bounds[0].lo_bpm == pytest.approx(120.0, abs=0.5)
    assert bounds[0].hi_bpm == pytest.approx(134.0, abs=0.5)
    # Z3 = 70-80% = 50+98 to 50+112 = 148-162
    assert bounds[2].lo_bpm == pytest.approx(148.0, abs=0.5)
    assert bounds[2].hi_bpm == pytest.approx(162.0, abs=0.5)
    # Z5 = 90-100% = 50+126 to 50+140 = 176-190
    assert bounds[4].hi_bpm == pytest.approx(190.0, abs=0.5)


def test_hrmax_zones_at_hrmax_190() -> None:
    """HRmax-5 fallback. 50/60/70/80/90/100% of 190 = 95/114/133/152/171/190."""
    bounds = hrmax_zones(190.0)
    assert len(bounds) == 5
    assert bounds[0].lo_bpm == pytest.approx(95.0, abs=0.5)
    assert bounds[2].hi_bpm == pytest.approx(152.0, abs=0.5)
    assert bounds[4].hi_bpm == pytest.approx(190.0, abs=0.5)


def test_derive_prefers_lthr() -> None:
    method, _, src = derive(lthr_bpm=170, rhr_bpm=50, hrmax_bpm=190)
    assert method == "lthr_friel_7"
    assert src == {"lthr": 170}


def test_derive_falls_back_to_karvonen_when_no_lthr() -> None:
    method, _, src = derive(lthr_bpm=None, rhr_bpm=50, hrmax_bpm=190)
    assert method == "karvonen_hrr_5"
    assert src == {"rhr": 50, "hrmax": 190}


def test_derive_falls_back_to_hrmax_when_no_lthr_no_rhr() -> None:
    method, _, src = derive(lthr_bpm=None, rhr_bpm=None, hrmax_bpm=190)
    assert method == "hrmax_5"
    assert src == {"hrmax": 190}


def test_derive_raises_when_nothing() -> None:
    with pytest.raises(ValueError):
        derive(lthr_bpm=None, rhr_bpm=None, hrmax_bpm=None)


def test_karvonen_rejects_rhr_above_hrmax() -> None:
    with pytest.raises(ValueError):
        karvonen_hrr_zones(200.0, 190.0)

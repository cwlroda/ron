"""TRIMP / CTL / ATL / TSB tests with deterministic inputs."""

from __future__ import annotations

from datetime import date, timedelta

from app.science.load import (
    daily_trimp_from_activities,
    ewma_load,
    trimp,
)


def test_trimp_zero_when_no_hr() -> None:
    assert trimp(duration_s=3600, avg_hr=None) == 0.0


def test_trimp_increases_with_intensity() -> None:
    easy = trimp(duration_s=3600, avg_hr=130, rhr=50, hrmax=190)
    hard = trimp(duration_s=3600, avg_hr=170, rhr=50, hrmax=190)
    assert hard > easy * 2  # exponential weighting


def test_trimp_increases_with_duration() -> None:
    short = trimp(duration_s=1800, avg_hr=150, rhr=50, hrmax=190)
    long = trimp(duration_s=3600, avg_hr=150, rhr=50, hrmax=190)
    assert long == short * 2


def test_ewma_load_constant_input_settles_to_input() -> None:
    """Apply 100 TRIMP every day for 200 days → CTL → 100, ATL → 100, TSB → 0."""
    start = date(2026, 1, 1)
    daily = {start + timedelta(days=i): 100.0 for i in range(200)}
    points = ewma_load(daily)
    last = points[-1]
    assert abs(last.ctl - 100.0) < 1.0
    assert abs(last.atl - 100.0) < 0.1
    assert abs(last.tsb) < 1.0


def test_ewma_load_atl_responds_faster_than_ctl() -> None:
    """Step from 0 to 100 TRIMP for 30 days → ATL nearly saturates, CTL still climbing."""
    start = date(2026, 1, 1)
    daily = {start + timedelta(days=i): 100.0 for i in range(30)}
    points = ewma_load(daily)
    last = points[-1]
    assert last.atl > last.ctl  # 7d EWMA > 42d EWMA after a step up
    assert last.atl > 90  # nearly saturated
    assert last.ctl < 80  # still climbing


def test_ewma_tsb_negative_during_load_buildup() -> None:
    """Negative TSB = fatigue exceeds fitness."""
    start = date(2026, 1, 1)
    daily = {start + timedelta(days=i): 120.0 for i in range(14)}
    points = ewma_load(daily)
    assert points[-1].tsb < 0


def test_daily_trimp_from_activities_aggregates_same_day() -> None:
    d = date(2026, 1, 1)
    activities = [(d, 1800, 150), (d, 1800, 150)]
    out = daily_trimp_from_activities(activities, rhr=50, hrmax=190)
    single = trimp(1800, 150, rhr=50, hrmax=190)
    assert abs(out[d] - 2 * single) < 1e-6

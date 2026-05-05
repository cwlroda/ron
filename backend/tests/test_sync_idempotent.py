"""Sync must be idempotent: running it twice over the same fixture changes
nothing in the DB on the second pass.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from sqlalchemy import func, select

from app.db.models import GarminActivity, GarminDaily, GarminUserMetric
from app.db.session import session_scope
from app.garmin.client import FixtureGarminClient, synthetic_six_months
from app.garmin.sync import normalize_activity_type, sync


@pytest.fixture
def fixture_client(tmp_path):
    """Six months of synthetic data, written to a fixture file the test can use."""
    import json

    fixture = synthetic_six_months(date(2026, 5, 1))
    path = tmp_path / "garmin_6mo.json"
    path.write_text(json.dumps(fixture, default=str))
    return FixtureGarminClient(path)


def _row_counts() -> dict[str, int]:
    with session_scope() as s:
        return {
            "activities": s.execute(select(func.count()).select_from(GarminActivity)).scalar_one(),
            "daily": s.execute(select(func.count()).select_from(GarminDaily)).scalar_one(),
            "metrics": s.execute(
                select(func.count()).select_from(GarminUserMetric)
            ).scalar_one(),
        }


def test_sync_is_idempotent(fresh_db, fixture_client):
    stats1 = sync(fixture_client, days_back_floor=200)
    counts1 = _row_counts()
    assert counts1["activities"] > 0
    assert counts1["daily"] > 0
    assert stats1.activities_inserted == counts1["activities"]

    # Second run: nothing new
    stats2 = sync(fixture_client, days_back_floor=200)
    counts2 = _row_counts()
    assert counts2 == counts1
    assert stats2.activities_inserted == 0
    assert stats2.daily_inserted == 0


def test_no_duplicate_activity_ids(fresh_db, fixture_client):
    sync(fixture_client, days_back_floor=200)
    sync(fixture_client, days_back_floor=200)
    with session_scope() as s:
        rows = s.execute(
            select(GarminActivity.activity_id, func.count()).group_by(GarminActivity.activity_id)
        ).all()
        for activity_id, count in rows:
            assert count == 1, f"duplicate activity_id {activity_id!r} ({count} rows)"


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("running", "running"),
        ("Running", "running"),
        ("trail_running", "trail_running"),
        ("treadmill_running", "treadmill_running"),
        ("track_running", "running"),
        ("indoor_running", "treadmill_running"),
        ("ultra_run", "running"),
        ("cycling", "cycling"),
        ("road_biking", "cycling"),
        ("lap_swimming", "swimming"),
        ("strength_training", "other"),
        ("", "other"),
        (None, "other"),
    ],
)
def test_normalize_activity_type(raw, expected):
    assert normalize_activity_type(raw) == expected

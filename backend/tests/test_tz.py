"""TZ correctness around midnight boundaries between UTC and SGT.

SGT is UTC+8. 23:30 SGT = 15:30 UTC. A scheduled session for ``date(2026, 5, 11)``
locally must NOT collapse onto May 10 in UTC during day-bucket comparisons.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from freezegun import freeze_time

from app.config import SG_TZ, now_sgt, today_sgt


@freeze_time("2026-05-11 15:30:00")  # UTC
def test_today_sgt_is_following_day_at_2330_sgt():
    """At 23:30 SGT (= 15:30 UTC), `today_sgt()` returns May 11 (the SGT date)."""
    n = now_sgt()
    assert n.tzinfo == SG_TZ
    assert n.hour == 23
    assert n.minute == 30
    assert today_sgt() == date(2026, 5, 11)


@freeze_time("2026-05-10 16:30:00")
def test_today_sgt_at_0030_after_midnight_sgt():
    """At 00:30 SGT (= 16:30 UTC the previous calendar day), today_sgt() is the SGT date."""
    assert now_sgt().hour == 0
    assert now_sgt().minute == 30
    assert today_sgt() == date(2026, 5, 11)


@freeze_time("2026-05-10 16:00:00")
def test_today_sgt_at_midnight_sgt_exactly():
    assert today_sgt() == date(2026, 5, 11)

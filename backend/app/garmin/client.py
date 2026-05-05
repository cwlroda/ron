"""Garmin Connect client wrapper.

Defines a Protocol so the sync layer is unit-testable against fixture data
without hitting Garmin. The real implementation uses ``garth``; the fixture
implementation reads pre-recorded JSON.

We deliberately do NOT use the Nicolasvegam MCP for parent-side bulk sync — see
ARCHITECTURE.md §5 for the rationale (no caching, no rate-limiting, MFA isn't
headless).
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date as Date
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Protocol


class GarminClient(Protocol):
    def login_or_resume(self) -> None: ...

    def iter_activities(self, after: datetime) -> Iterator[dict[str, Any]]: ...

    def get_daily_health_snapshot(self, day: Date) -> dict[str, Any]: ...

    def get_user_metrics(self) -> dict[str, Any]: ...


# ---------------------------------------------------------------------------
# Real (garth) client
# ---------------------------------------------------------------------------


class GarthClient:
    """Thin wrapper over the ``garth`` library."""

    def __init__(self, email: str, password: str, token_dir: str = "") -> None:
        self.email = email
        self.password = password
        self.token_dir = token_dir or str(Path.home() / ".garth")

    def login_or_resume(self) -> None:
        import garth  # local import — we want fixture clients to work without garth installed

        token_dir = Path(self.token_dir)
        try:
            garth.resume(str(token_dir))
            # Validate by fetching the username
            _ = garth.client.username
            return
        except Exception:
            pass

        # Fresh login — will prompt for MFA via input() if Garmin requires it.
        # That's why we ship scripts/bootstrap_garmin_mfa.sh: run this once
        # interactively, then it's headless.
        garth.login(self.email, self.password)
        token_dir.mkdir(parents=True, exist_ok=True)
        garth.save(str(token_dir))

    def iter_activities(self, after: datetime) -> Iterator[dict[str, Any]]:
        import garth

        # Page through Garmin's activity-search endpoint. Newest first; stop
        # once we cross the cursor.
        start = 0
        page = 100
        while True:
            params = {
                "start": start,
                "limit": page,
                "startDate": after.date().isoformat(),
            }
            batch = garth.connectapi(
                "/activitylist-service/activities/search/activities", params=params
            )
            if not batch:
                return
            for activity in batch:
                start_time_str = activity.get("startTimeGMT") or activity.get("startTimeLocal")
                if not start_time_str:
                    continue
                start_time = datetime.fromisoformat(start_time_str.replace("Z", "+00:00"))
                if start_time.tzinfo is None:
                    start_time = start_time.replace(tzinfo=datetime.utcnow().astimezone().tzinfo)
                if start_time <= after:
                    return
                yield activity
            start += page
            if len(batch) < page:
                return

    def get_daily_health_snapshot(self, day: Date) -> dict[str, Any]:
        import garth

        d = day.isoformat()
        # Pull each metric. Failures on individual sub-calls are logged and
        # the field is left null — Garmin sometimes lacks a sleep score etc.
        snap: dict[str, Any] = {"date": d}
        for key, path in [
            ("rhr", f"/wellness-service/wellness/dailyHeartRate/{garth.client.username}"),
            ("hrv", f"/hrv-service/hrv/{d}"),
            ("sleep", f"/wellness-service/wellness/dailySleepData/{garth.client.username}"),
            ("body_battery", f"/wellness-service/wellness/dailyStress/{d}"),
            ("stress", f"/wellness-service/wellness/dailyStress/{d}"),
        ]:
            try:
                snap[key] = garth.connectapi(path, params={"date": d})
            except Exception as exc:
                snap[key] = {"error": str(exc)}
        return snap

    def get_user_metrics(self) -> dict[str, Any]:
        import garth

        out: dict[str, Any] = {}
        try:
            out["vo2max"] = garth.connectapi(
                "/userstats-service/wellness/daily/" + str(garth.client.profile["userProfilePk"])
            )
        except Exception as exc:
            out["vo2max_error"] = str(exc)
        try:
            out["thresholds"] = garth.connectapi(
                "/biometric-service/biometric/latestRunningLactateThreshold"
            )
        except Exception as exc:
            out["thresholds_error"] = str(exc)
        return out


# ---------------------------------------------------------------------------
# Fixture client (deterministic; used for tests + demo without credentials)
# ---------------------------------------------------------------------------


class FixtureGarminClient:
    """Reads pre-recorded JSON fixture files. Deterministic, fast, no network."""

    def __init__(self, fixture_path: Path) -> None:
        self.path = Path(fixture_path)
        self._data: dict[str, Any] | None = None

    def _load(self) -> dict[str, Any]:
        if self._data is None:
            self._data = json.loads(self.path.read_text())
        return self._data

    def login_or_resume(self) -> None:
        # Validate the file exists and is well-formed
        self._load()

    def iter_activities(self, after: datetime) -> Iterator[dict[str, Any]]:
        for activity in self._load().get("activities", []):
            start_time_str = activity.get("startTimeGMT") or activity.get("startTimeLocal")
            if not start_time_str:
                continue
            start_time = datetime.fromisoformat(start_time_str.replace("Z", "+00:00"))
            if start_time.tzinfo is None:
                from datetime import timezone

                start_time = start_time.replace(tzinfo=timezone.utc)
            after_aware = after if after.tzinfo else after.replace(tzinfo=start_time.tzinfo)
            if start_time > after_aware:
                yield activity

    def get_daily_health_snapshot(self, day: Date) -> dict[str, Any]:
        snaps = self._load().get("daily", {})
        return snaps.get(day.isoformat(), {"date": day.isoformat()})

    def get_user_metrics(self) -> dict[str, Any]:
        return self._load().get("user_metrics", {})


def synthetic_six_months(end: Date) -> dict[str, Any]:
    """Generate a deterministic 6-month fixture for tests + the seed_demo script.

    Produces a runner who currently runs ~30 km/wk, 4 days/wk, 5K best ~24:00.
    All data is plausible but obviously synthetic. Activities are spaced so
    test_invariants and test_sync_idempotent can use this as ground truth.
    """
    from datetime import timezone

    activities = []
    daily = {}
    start = end - timedelta(days=180)
    days = (end - start).days

    # Roughly 4 runs/week, weekdays MO/WE/FR + Sunday long
    plan_days = {0, 2, 4, 6}  # Mon, Wed, Fri, Sun (Mon=0)

    for i in range(days):
        d = start + timedelta(days=i)
        # Daily wellness for every day
        daily[d.isoformat()] = {
            "date": d.isoformat(),
            "rhr": {"restingHeartRate": 52 + (i % 5)},
            "hrv": {"weeklyAvg": 48 + (i % 7), "lastNightAvg": 47 + (i % 9)},
            "sleep": {
                "dailySleepDTO": {
                    "sleepScore": 75 + (i % 15),
                    "sleepTimeSeconds": 7 * 3600 - (i % 5) * 600,
                }
            },
            "body_battery": {"max": 85 - (i % 10), "min": 30 + (i % 8)},
            "stress": {"avgStressLevel": 25 + (i % 15)},
        }
        if d.weekday() in plan_days:
            is_long = d.weekday() == 6
            distance_km = 14.0 if is_long else 6.5
            duration_s = distance_km * 60 * (5.5 if is_long else 5.2)
            activities.append(
                {
                    "activityId": f"synthetic-{i:03d}",
                    "activityType": {"typeKey": "running"},
                    "startTimeGMT": datetime.combine(d, datetime.min.time())
                    .replace(hour=23, tzinfo=timezone.utc)
                    .isoformat(),  # 07:00 SGT next day
                    "startTimeLocal": datetime.combine(d, datetime.min.time())
                    .replace(hour=7)
                    .isoformat(),
                    "distance": distance_km * 1000,
                    "duration": duration_s,
                    "averageHR": 145 if is_long else 152,
                    "maxHR": 165 if is_long else 172,
                    "averagePace": duration_s / distance_km,  # s/km
                    "elevationGain": 30 + (i % 40),
                    "trainingEffectAerobic": 3.4 if is_long else 2.8,
                    "trainingEffectAnaerobic": 0.5 if is_long else 1.4,
                    "activityTrainingLoad": 110 if is_long else 70,
                }
            )

    return {
        "activities": activities,
        "daily": daily,
        "user_metrics": {
            "vo2max": {"vo2MaxValue": 50.5, "calendarDate": end.isoformat()},
            "thresholds": {
                "heartRate": 168,  # LTHR
                "speed": 3.7,  # m/s, ≈ 4:30/km
                "calendarDate": end.isoformat(),
            },
        },
    }

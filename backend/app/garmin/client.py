"""Garmin Connect client wrapper.

Defines a Protocol so the sync layer is unit-testable against fixture data
without hitting Garmin. The real implementation uses ``cyberjunky/python-garminconnect``
(``garminconnect`` on PyPI), which itself uses ``curl_cffi`` to bypass
Garmin's Cloudflare TLS-fingerprint check.

Why not ``garth``? It was deprecated in March 2026 after Garmin tightened
their auth flow (TLS fingerprinting blocks the mobile User-Agent that garth
relied on). See https://github.com/matin/garth/discussions/222.
``garminconnect`` replaced its own garth dependency with a native auth engine
that handles MFA, OAuth refresh, and the TLS impersonation transparently.

Why still not the Nicolasvegam Garmin MCP for parent-side bulk sync? See
ARCHITECTURE.md §5 — no internal caching, no headless MFA, every read costs
subscription quota in the subprocess. The MCP is reserved for live overnight
reads from inside the coach subprocess.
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
# Real (garminconnect / cyberjunky) client
# ---------------------------------------------------------------------------


class GarminConnectClient:
    """Thin wrapper over the ``garminconnect`` library (Cloudflare-safe via curl_cffi).

    First-time login is interactive (prompts for MFA on stdin). Subsequent calls
    reuse the OAuth tokens cached at ``token_dir`` (default ``~/.garminconnect/``).
    The DI access token auto-refreshes ~every 18h using the OAuth refresh token,
    which itself rotates on each use and stays valid for ~30d as long as the app
    runs at least once per month.
    """

    def __init__(self, email: str, password: str, token_dir: str = "") -> None:
        self.email = email
        self.password = password
        self.token_dir = token_dir or str(Path.home() / ".garminconnect")
        self._api: Any | None = None  # type: garminconnect.Garmin

    def _client(self):
        from garminconnect import Garmin  # local import keeps fixture-only paths free of dep

        if self._api is None:
            self._api = Garmin(
                self.email,
                self.password,
                prompt_mfa=lambda: input("Garmin MFA code: "),
            )
        return self._api

    def login_or_resume(self) -> None:
        api = self._client()
        Path(self.token_dir).mkdir(parents=True, exist_ok=True)
        # ``login(tokenstore=...)`` resumes from cached tokens if present;
        # otherwise it does a fresh login (calling ``prompt_mfa`` if Garmin
        # requires it) and persists the tokens to ``token_dir``.
        api.login(self.token_dir)

    def iter_activities(self, after: datetime) -> Iterator[dict[str, Any]]:
        api = self._client()
        end = datetime.now(after.tzinfo) if after.tzinfo else datetime.utcnow()
        # garminconnect expects ISO date strings.
        start_iso = after.date().isoformat()
        end_iso = end.date().isoformat()
        # We pull running-only here; the parent sync layer normalizes activity
        # type but we cut down server cost by filtering at source.
        rows = api.get_activities_by_date(start_iso, end_iso, activitytype="running")
        for activity in rows:
            start_str = activity.get("startTimeGMT") or activity.get("startTimeLocal")
            if not start_str:
                continue
            from datetime import timezone as _tz

            text = str(start_str).replace("Z", "+00:00")
            try:
                start_time = datetime.fromisoformat(text)
            except ValueError:
                continue
            if start_time.tzinfo is None:
                start_time = start_time.replace(tzinfo=_tz.utc)
            after_aware = after if after.tzinfo else after.replace(tzinfo=_tz.utc)
            if start_time <= after_aware:
                continue
            yield activity

    def get_daily_health_snapshot(self, day: Date) -> dict[str, Any]:
        """Aggregate the daily wellness signals our coach actually uses.

        ``garminconnect`` exposes one method per metric, so we fan out and
        merge — failures on any individual sub-call are captured in the
        returned dict so downstream code can decide whether to backfill.
        """
        api = self._client()
        d = day.isoformat()
        snap: dict[str, Any] = {"date": d}
        for key, fn, args in [
            ("rhr", api.get_heart_rates, (d,)),
            ("hrv", api.get_hrv_data, (d,)),
            ("sleep", api.get_sleep_data, (d,)),
            ("stress", api.get_all_day_stress, (d,)),
            ("body_battery", api.get_body_battery, (d, d)),
            ("training_readiness", api.get_training_readiness, (d,)),
        ]:
            try:
                snap[key] = fn(*args)
            except Exception as exc:
                snap[key] = {"error": str(exc)}
        return snap

    def get_user_metrics(self) -> dict[str, Any]:
        api = self._client()
        today_iso = Date.today().isoformat()
        out: dict[str, Any] = {}
        try:
            out["vo2max"] = api.get_max_metrics(today_iso)
        except Exception as exc:
            out["vo2max_error"] = str(exc)
        try:
            out["thresholds"] = api.get_lactate_threshold(latest=True)
        except Exception as exc:
            out["thresholds_error"] = str(exc)
        try:
            out["training_status"] = api.get_training_status(today_iso)
        except Exception as exc:
            out["training_status_error"] = str(exc)
        try:
            out["race_predictions"] = api.get_race_predictions()
        except Exception as exc:
            out["race_predictions_error"] = str(exc)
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

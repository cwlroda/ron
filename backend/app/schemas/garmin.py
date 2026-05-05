"""Garmin-shaped Pydantic models that the sync layer builds before insert."""

from __future__ import annotations

from datetime import date as Date
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class GarminActivityIn(BaseModel):
    activity_id: str
    type: str
    activity_type_normalized: str
    start_time_utc: datetime
    start_time_local: datetime | None = None
    distance_m: float | None = None
    duration_s: float | None = None
    avg_hr: float | None = None
    max_hr: float | None = None
    avg_pace_s_per_km: float | None = None
    elevation_gain_m: float | None = None
    training_effect_aerobic: float | None = None
    training_effect_anaerobic: float | None = None
    training_load: float | None = None
    raw_json: dict[str, Any]


class GarminDailyIn(BaseModel):
    date: Date
    resting_hr: float | None = None
    hrv_overnight: float | None = None
    sleep_score: float | None = None
    sleep_duration_s: float | None = None
    body_battery_max: float | None = None
    body_battery_min: float | None = None
    stress_avg: float | None = None
    raw_json: dict[str, Any]


class GarminUserMetricsIn(BaseModel):
    measured_at: datetime
    vo2max_running: float | None = None
    lthr_bpm: float | None = None
    lt_pace_s_per_km: float | None = None
    max_hr: float | None = None
    fitness_age: float | None = None
    raw_json: dict[str, Any]

"""Settings + diagnostics endpoints."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from ..config import settings
from ..db.models import CostLedgerDaily, GarminUserMetric
from ..db.session import session_scope

router = APIRouter()


class SettingsRead(BaseModel):
    coach_mode: str
    auto_pause_distance_tolerance_pct: float
    auto_pause_duration_tolerance_min: float
    auto_pause_consecutive_misses: int
    open_meteo_lat: float
    open_meteo_lon: float


class CostSummary(BaseModel):
    today_usd: float
    last_7d_usd: float
    last_30d_usd: float
    runs_today: int


class UserMetricsRead(BaseModel):
    measured_at: datetime | None
    vo2max_running: float | None
    lthr_bpm: float | None
    lt_pace_s_per_km: float | None
    max_hr: float | None
    fitness_age: float | None


@router.get("/settings", response_model=SettingsRead)
def get_settings() -> SettingsRead:
    cfg = settings()
    return SettingsRead(
        coach_mode=cfg.coach_mode,
        auto_pause_distance_tolerance_pct=cfg.auto_pause_distance_tolerance_pct,
        auto_pause_duration_tolerance_min=cfg.auto_pause_duration_tolerance_min,
        auto_pause_consecutive_misses=cfg.auto_pause_consecutive_misses,
        open_meteo_lat=cfg.open_meteo_lat,
        open_meteo_lon=cfg.open_meteo_lon,
    )


@router.get("/settings/cost", response_model=CostSummary)
def get_cost_summary() -> CostSummary:
    today = datetime.now(timezone.utc).date()
    with session_scope() as s:
        rows = s.execute(
            select(CostLedgerDaily).where(CostLedgerDaily.date >= today - timedelta(days=30))
        ).scalars().all()
    today_usd = next((r.total_usd for r in rows if r.date == today), 0.0)
    runs_today = next((r.num_runs for r in rows if r.date == today), 0)
    last_7d = sum(r.total_usd for r in rows if r.date >= today - timedelta(days=7))
    last_30d = sum(r.total_usd for r in rows)
    return CostSummary(
        today_usd=today_usd,
        last_7d_usd=last_7d,
        last_30d_usd=last_30d,
        runs_today=runs_today,
    )


@router.get("/settings/zones", response_model=UserMetricsRead | None)
def get_zones() -> UserMetricsRead | None:
    with session_scope() as s:
        m = s.execute(
            select(GarminUserMetric).order_by(GarminUserMetric.measured_at.desc()).limit(1)
        ).scalar_one_or_none()
        if m is None:
            return None
        return UserMetricsRead(
            measured_at=m.measured_at,
            vo2max_running=m.vo2max_running,
            lthr_bpm=m.lthr_bpm,
            lt_pace_s_per_km=m.lt_pace_s_per_km,
            max_hr=m.max_hr,
            fitness_age=m.fitness_age,
        )

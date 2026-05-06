"""Garmin sync endpoints."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from ..config import REPO_ROOT, settings
from ..db.models import GarminActivity, GarminDaily
from ..db.session import session_scope
from ..garmin.client import FixtureGarminClient, GarminConnectClient, synthetic_six_months
from ..garmin.sync import SyncStats, sync as run_sync

router = APIRouter()


class SyncResult(BaseModel):
    activities_inserted: int
    daily_inserted: int
    user_metrics_inserted: int
    activities_already_present: int
    daily_already_present: int
    activities_total: int
    daily_total: int


def _build_client():
    cfg = settings()
    if cfg.coach_mode == "fake":
        fixture_path = REPO_ROOT / "backend" / "tests" / "fixtures" / "garmin_6mo.json"
        if not fixture_path.exists():
            import json

            fixture_path.parent.mkdir(parents=True, exist_ok=True)
            fixture_path.write_text(
                json.dumps(synthetic_six_months(date.today()), default=str)
            )
        return FixtureGarminClient(fixture_path)
    return GarminConnectClient(cfg.garmin_email, cfg.garmin_password, cfg.garmin_token_dir)


@router.post("/sync", response_model=SyncResult)
def sync_garmin() -> SyncResult:
    try:
        client = _build_client()
        stats: SyncStats = run_sync(client)
    except Exception as exc:
        raise HTTPException(500, detail=f"sync failed: {exc}") from exc

    with session_scope() as s:
        a_total = s.execute(select(GarminActivity)).scalars().all()
        d_total = s.execute(select(GarminDaily)).scalars().all()
    return SyncResult(
        activities_inserted=stats.activities_inserted,
        daily_inserted=stats.daily_inserted,
        user_metrics_inserted=stats.user_metrics_inserted,
        activities_already_present=stats.activities_already_present,
        daily_already_present=stats.daily_already_present,
        activities_total=len(a_total),
        daily_total=len(d_total),
    )

"""API-side request/response models that aren't the CoachResponse contract."""

from __future__ import annotations

from datetime import date as Date
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class GoalCreate(BaseModel):
    type: Literal["time", "distance", "combined"]
    target_distance_m: float | None = None
    target_time_s: float | None = None
    race_date: Date | None = None
    frequency_per_week: int = Field(..., ge=1, le=7)
    training_days_iso: str  # "MO,WE,FR,SU"
    weeks_total: int = Field(..., ge=1, le=52)


class GoalRead(GoalCreate):
    id: int
    status: str
    created_at: datetime


class SessionRead(BaseModel):
    id: int
    plan_version_id: int
    date: Date
    status: str
    workout_type: str
    structure_json: dict
    targets_json: dict
    total_distance_km: float | None
    total_duration_s_est: float | None
    notes_md: str
    completed_activity_id: int | None


class PlanVersionRead(BaseModel):
    id: int
    goal_id: int
    version: int
    generated_at: datetime
    rationale_md: str
    feasibility_assessment_md: str
    hr_zones_json: dict
    pace_zones_json: dict
    full_plan_json: dict
    is_active: bool
    validation_passed: bool


class TriggerResponse(BaseModel):
    plan_event_id: int
    claude_code_run_id: int | None
    plan_version_id: int | None
    validation_passed: bool
    error_md: str | None = None


class CostLedgerRead(BaseModel):
    date: Date
    total_usd: float
    num_runs: int


class RescheduleRequest(BaseModel):
    new_date: Date

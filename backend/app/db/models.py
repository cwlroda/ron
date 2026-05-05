"""SQLAlchemy 2.0 typed models. Field shapes match the spec; additions noted in ARCHITECTURE.md §6."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------------------
# Garmin-sourced data
# ---------------------------------------------------------------------------


class GarminActivity(Base):
    __tablename__ = "garmin_activities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    activity_id: Mapped[str] = mapped_column(String, unique=True, index=True)
    type: Mapped[str] = mapped_column(String, index=True)
    activity_type_normalized: Mapped[str] = mapped_column(String, index=True)
    start_time_utc: Mapped[datetime] = mapped_column(DateTime, index=True)
    start_time_local: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    distance_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_hr: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_hr: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_pace_s_per_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    elevation_gain_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    training_effect_aerobic: Mapped[float | None] = mapped_column(Float, nullable=True)
    training_effect_anaerobic: Mapped[float | None] = mapped_column(Float, nullable=True)
    training_load: Mapped[float | None] = mapped_column(Float, nullable=True)

    raw_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    inserted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class GarminDaily(Base):
    __tablename__ = "garmin_daily"

    date: Mapped[date] = mapped_column(Date, primary_key=True)
    resting_hr: Mapped[float | None] = mapped_column(Float, nullable=True)
    hrv_overnight: Mapped[float | None] = mapped_column(Float, nullable=True)
    sleep_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    sleep_duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    body_battery_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    body_battery_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    stress_avg: Mapped[float | None] = mapped_column(Float, nullable=True)
    raw_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    inserted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class GarminUserMetric(Base):
    __tablename__ = "garmin_user_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    measured_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    vo2max_running: Mapped[float | None] = mapped_column(Float, nullable=True)
    lthr_bpm: Mapped[float | None] = mapped_column(Float, nullable=True)
    lt_pace_s_per_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_hr: Mapped[float | None] = mapped_column(Float, nullable=True)
    fitness_age: Mapped[float | None] = mapped_column(Float, nullable=True)
    raw_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    inserted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("measured_at", name="uq_user_metric_measured_at"),)


# ---------------------------------------------------------------------------
# Goals + plan + sessions
# ---------------------------------------------------------------------------


class Goal(Base):
    __tablename__ = "goals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(String)  # "time" | "distance" | "combined"
    target_distance_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_time_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    race_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    frequency_per_week: Mapped[int] = mapped_column(Integer)
    training_days_iso: Mapped[str] = mapped_column(String)  # e.g. "MO,WE,FR,SU"
    weeks_total: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String, default="active")  # active|paused|completed|abandoned
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    plan_versions: Mapped[list["TrainingPlanVersion"]] = relationship(back_populates="goal")


class TrainingPlanVersion(Base):
    __tablename__ = "training_plan_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    goal_id: Mapped[int] = mapped_column(ForeignKey("goals.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    generated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    trigger_event_id: Mapped[int | None] = mapped_column(
        ForeignKey("plan_events.id"), nullable=True
    )
    rationale_md: Mapped[str] = mapped_column(Text, default="")
    feasibility_assessment_md: Mapped[str] = mapped_column(Text, default="")
    hr_zones_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    pace_zones_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    full_plan_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    is_active: Mapped[bool] = mapped_column(default=True)
    validation_passed: Mapped[bool] = mapped_column(default=True)

    goal: Mapped[Goal] = relationship(back_populates="plan_versions")
    sessions: Mapped[list["TrainingSession"]] = relationship(back_populates="plan_version")

    __table_args__ = (UniqueConstraint("goal_id", "version", name="uq_goal_version"),)


class TrainingSession(Base):
    __tablename__ = "training_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    plan_version_id: Mapped[int] = mapped_column(
        ForeignKey("training_plan_versions.id"), index=True
    )
    date: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(
        String, default="scheduled"
    )  # scheduled | completed | skipped | rescheduled | paused
    workout_type: Mapped[str] = mapped_column(String)
    structure_json: Mapped[dict[str, Any]] = mapped_column(JSON)  # warmup/main/cooldown segments
    targets_json: Mapped[dict[str, Any]] = mapped_column(JSON)  # pace + HR + RPE
    total_distance_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_duration_s_est: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes_md: Mapped[str] = mapped_column(Text, default="")
    completed_activity_id: Mapped[int | None] = mapped_column(
        ForeignKey("garmin_activities.id"), nullable=True
    )

    plan_version: Mapped[TrainingPlanVersion] = relationship(back_populates="sessions")


# ---------------------------------------------------------------------------
# Audit log + claude_code subprocess accounting
# ---------------------------------------------------------------------------


class PlanEvent(Base):
    __tablename__ = "plan_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(String, index=True)
    # initial_generation | morning_check | reschedule | pause | resume |
    # manual_regen | auto_pause_on_skip
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    claude_code_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("claude_code_runs.id"), nullable=True
    )
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class ClaudeCodeRun(Base):
    __tablename__ = "claude_code_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String, unique=True, index=True)
    trigger_type: Mapped[str] = mapped_column(String)
    input_prompt_hash: Mapped[str] = mapped_column(String)
    model: Mapped[str | None] = mapped_column(String, nullable=True)
    mcp_config_path: Mapped[str | None] = mapped_column(String, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stream_json_path: Mapped[str | None] = mapped_column(String, nullable=True)
    result_json_path: Mapped[str | None] = mapped_column(String, nullable=True)
    prompt_path: Mapped[str | None] = mapped_column(String, nullable=True)
    total_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    num_turns: Mapped[int | None] = mapped_column(Integer, nullable=True)
    session_id: Mapped[str | None] = mapped_column(String, nullable=True)
    validation_passed: Mapped[bool] = mapped_column(default=False)
    error_md: Mapped[str | None] = mapped_column(Text, nullable=True)


class CostLedgerDaily(Base):
    __tablename__ = "cost_ledger_daily"

    date: Mapped[date] = mapped_column(Date, primary_key=True)
    total_usd: Mapped[float] = mapped_column(Float, default=0.0)
    num_runs: Mapped[int] = mapped_column(Integer, default=0)

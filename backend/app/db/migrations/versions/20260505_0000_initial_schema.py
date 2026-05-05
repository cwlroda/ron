"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-05-05

Creates the 9 tables described in ARCHITECTURE.md §6:

  garmin_activities, garmin_daily, garmin_user_metrics,
  goals, training_plan_versions, training_sessions,
  plan_events, claude_code_runs, cost_ledger_daily.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "garmin_activities",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("activity_id", sa.String, nullable=False, unique=True, index=True),
        sa.Column("type", sa.String, nullable=False, index=True),
        sa.Column("activity_type_normalized", sa.String, nullable=False, index=True),
        sa.Column("start_time_utc", sa.DateTime, nullable=False, index=True),
        sa.Column("start_time_local", sa.DateTime, nullable=True),
        sa.Column("distance_m", sa.Float, nullable=True),
        sa.Column("duration_s", sa.Float, nullable=True),
        sa.Column("avg_hr", sa.Float, nullable=True),
        sa.Column("max_hr", sa.Float, nullable=True),
        sa.Column("avg_pace_s_per_km", sa.Float, nullable=True),
        sa.Column("elevation_gain_m", sa.Float, nullable=True),
        sa.Column("training_effect_aerobic", sa.Float, nullable=True),
        sa.Column("training_effect_anaerobic", sa.Float, nullable=True),
        sa.Column("training_load", sa.Float, nullable=True),
        sa.Column("raw_json", sa.JSON, nullable=False),
        sa.Column("inserted_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "garmin_daily",
        sa.Column("date", sa.Date, primary_key=True),
        sa.Column("resting_hr", sa.Float, nullable=True),
        sa.Column("hrv_overnight", sa.Float, nullable=True),
        sa.Column("sleep_score", sa.Float, nullable=True),
        sa.Column("sleep_duration_s", sa.Float, nullable=True),
        sa.Column("body_battery_max", sa.Float, nullable=True),
        sa.Column("body_battery_min", sa.Float, nullable=True),
        sa.Column("stress_avg", sa.Float, nullable=True),
        sa.Column("raw_json", sa.JSON, nullable=False),
        sa.Column("inserted_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "garmin_user_metrics",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("measured_at", sa.DateTime, nullable=False, index=True, unique=True),
        sa.Column("vo2max_running", sa.Float, nullable=True),
        sa.Column("lthr_bpm", sa.Float, nullable=True),
        sa.Column("lt_pace_s_per_km", sa.Float, nullable=True),
        sa.Column("max_hr", sa.Float, nullable=True),
        sa.Column("fitness_age", sa.Float, nullable=True),
        sa.Column("raw_json", sa.JSON, nullable=False),
        sa.Column("inserted_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "goals",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("type", sa.String, nullable=False),
        sa.Column("target_distance_m", sa.Float, nullable=True),
        sa.Column("target_time_s", sa.Float, nullable=True),
        sa.Column("race_date", sa.Date, nullable=True),
        sa.Column("frequency_per_week", sa.Integer, nullable=False),
        sa.Column("training_days_iso", sa.String, nullable=False),
        sa.Column("weeks_total", sa.Integer, nullable=False),
        sa.Column("status", sa.String, nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "claude_code_runs",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.String, nullable=False, unique=True, index=True),
        sa.Column("trigger_type", sa.String, nullable=False),
        sa.Column("input_prompt_hash", sa.String, nullable=False),
        sa.Column("model", sa.String, nullable=True),
        sa.Column("mcp_config_path", sa.String, nullable=True),
        sa.Column("started_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column("ended_at", sa.DateTime, nullable=True),
        sa.Column("exit_code", sa.Integer, nullable=True),
        sa.Column("stream_json_path", sa.String, nullable=True),
        sa.Column("result_json_path", sa.String, nullable=True),
        sa.Column("prompt_path", sa.String, nullable=True),
        sa.Column("total_cost_usd", sa.Float, nullable=True),
        sa.Column("num_turns", sa.Integer, nullable=True),
        sa.Column("session_id", sa.String, nullable=True),
        sa.Column("validation_passed", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("error_md", sa.Text, nullable=True),
    )

    op.create_table(
        "plan_events",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("type", sa.String, nullable=False, index=True),
        sa.Column("payload_json", sa.JSON, nullable=False),
        sa.Column(
            "claude_code_run_id",
            sa.Integer,
            sa.ForeignKey("claude_code_runs.id"),
            nullable=True,
        ),
        sa.Column(
            "occurred_at", sa.DateTime, nullable=False, server_default=sa.func.now(), index=True
        ),
    )

    op.create_table(
        "training_plan_versions",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("goal_id", sa.Integer, sa.ForeignKey("goals.id"), nullable=False, index=True),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("generated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column(
            "trigger_event_id", sa.Integer, sa.ForeignKey("plan_events.id"), nullable=True
        ),
        sa.Column("rationale_md", sa.Text, nullable=False, server_default=""),
        sa.Column("feasibility_assessment_md", sa.Text, nullable=False, server_default=""),
        sa.Column("hr_zones_json", sa.JSON, nullable=False),
        sa.Column("pace_zones_json", sa.JSON, nullable=False),
        sa.Column("full_plan_json", sa.JSON, nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("validation_passed", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("goal_id", "version", name="uq_goal_version"),
    )

    op.create_table(
        "training_sessions",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "plan_version_id",
            sa.Integer,
            sa.ForeignKey("training_plan_versions.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("date", sa.Date, nullable=False, index=True),
        sa.Column("status", sa.String, nullable=False, server_default="scheduled"),
        sa.Column("workout_type", sa.String, nullable=False),
        sa.Column("structure_json", sa.JSON, nullable=False),
        sa.Column("targets_json", sa.JSON, nullable=False),
        sa.Column("total_distance_km", sa.Float, nullable=True),
        sa.Column("total_duration_s_est", sa.Float, nullable=True),
        sa.Column("notes_md", sa.Text, nullable=False, server_default=""),
        sa.Column(
            "completed_activity_id",
            sa.Integer,
            sa.ForeignKey("garmin_activities.id"),
            nullable=True,
        ),
    )

    op.create_table(
        "cost_ledger_daily",
        sa.Column("date", sa.Date, primary_key=True),
        sa.Column("total_usd", sa.Float, nullable=False, server_default="0"),
        sa.Column("num_runs", sa.Integer, nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_table("cost_ledger_daily")
    op.drop_table("training_sessions")
    op.drop_table("training_plan_versions")
    op.drop_table("plan_events")
    op.drop_table("claude_code_runs")
    op.drop_table("goals")
    op.drop_table("garmin_user_metrics")
    op.drop_table("garmin_daily")
    op.drop_table("garmin_activities")

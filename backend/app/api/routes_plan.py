"""Plan + goal endpoints."""

from __future__ import annotations

from datetime import date as Date

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from ..coach import triggers
from ..db.models import Goal, TrainingPlanVersion, TrainingSession
from ..db.session import session_scope
from ..schemas.plan import (
    GoalCreate,
    GoalRead,
    PlanVersionRead,
    SessionRead,
    TriggerResponse,
)

router = APIRouter()


@router.post("/goals", response_model=TriggerResponse, status_code=status.HTTP_201_CREATED)
def create_goal(payload: GoalCreate) -> TriggerResponse:
    with session_scope() as s:
        # Mark any existing active goal as completed first
        for old in s.execute(select(Goal).where(Goal.status == "active")).scalars():
            old.status = "completed"
        g = Goal(
            type=payload.type,
            target_distance_m=payload.target_distance_m,
            target_time_s=payload.target_time_s,
            race_date=payload.race_date,
            frequency_per_week=payload.frequency_per_week,
            training_days_iso=payload.training_days_iso,
            weeks_total=payload.weeks_total,
            status="active",
        )
        s.add(g)
        s.flush()
        gid = g.id

    inv = triggers.initial_plan(gid)
    return TriggerResponse(
        plan_event_id=inv.plan_event_id,
        claude_code_run_id=inv.claude_code_run_id,
        plan_version_id=inv.plan_version_id,
        validation_passed=inv.validation_passed,
        error_md=inv.error_md,
    )


@router.get("/goals/active", response_model=GoalRead | None)
def get_active_goal() -> GoalRead | None:
    with session_scope() as s:
        g = s.execute(
            select(Goal).where(Goal.status == "active").order_by(Goal.created_at.desc()).limit(1)
        ).scalar_one_or_none()
        if g is None:
            return None
        return GoalRead(
            id=g.id,
            type=g.type,
            target_distance_m=g.target_distance_m,
            target_time_s=g.target_time_s,
            race_date=g.race_date,
            frequency_per_week=g.frequency_per_week,
            training_days_iso=g.training_days_iso,
            weeks_total=g.weeks_total,
            status=g.status,
            created_at=g.created_at,
        )


@router.get("/plan/active", response_model=PlanVersionRead | None)
def get_active_plan() -> PlanVersionRead | None:
    with session_scope() as s:
        pv = s.execute(
            select(TrainingPlanVersion)
            .where(TrainingPlanVersion.is_active.is_(True))
            .order_by(TrainingPlanVersion.generated_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        if pv is None:
            return None
        return _serialize_pv(pv)


@router.get("/sessions", response_model=list[SessionRead])
def list_sessions(start: Date | None = None, end: Date | None = None) -> list[SessionRead]:
    with session_scope() as s:
        pv = s.execute(
            select(TrainingPlanVersion)
            .where(TrainingPlanVersion.is_active.is_(True))
            .order_by(TrainingPlanVersion.generated_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        if pv is None:
            return []
        q = select(TrainingSession).where(TrainingSession.plan_version_id == pv.id)
        if start is not None:
            q = q.where(TrainingSession.date >= start)
        if end is not None:
            q = q.where(TrainingSession.date <= end)
        rows = s.execute(q.order_by(TrainingSession.date)).scalars().all()
        return [_serialize_sess(r) for r in rows]


@router.get("/sessions/{session_id}", response_model=SessionRead)
def get_session(session_id: int) -> SessionRead:
    with session_scope() as s:
        r = s.get(TrainingSession, session_id)
        if r is None:
            raise HTTPException(404)
        return _serialize_sess(r)


@router.post("/sessions/{session_id}/reschedule", response_model=TriggerResponse)
def reschedule(session_id: int, new_date: Date) -> TriggerResponse:
    inv = triggers.reschedule(session_id, new_date)
    return TriggerResponse(
        plan_event_id=inv.plan_event_id,
        claude_code_run_id=inv.claude_code_run_id,
        plan_version_id=inv.plan_version_id,
        validation_passed=inv.validation_passed,
        error_md=inv.error_md,
    )


# ---------------------------------------------------------------------------


def _serialize_pv(pv: TrainingPlanVersion) -> PlanVersionRead:
    return PlanVersionRead(
        id=pv.id,
        goal_id=pv.goal_id,
        version=pv.version,
        generated_at=pv.generated_at,
        rationale_md=pv.rationale_md,
        feasibility_assessment_md=pv.feasibility_assessment_md,
        hr_zones_json=pv.hr_zones_json,
        pace_zones_json=pv.pace_zones_json,
        full_plan_json=pv.full_plan_json,
        is_active=pv.is_active,
        validation_passed=pv.validation_passed,
    )


def _serialize_sess(r: TrainingSession) -> SessionRead:
    return SessionRead(
        id=r.id,
        plan_version_id=r.plan_version_id,
        date=r.date,
        status=r.status,
        workout_type=r.workout_type,
        structure_json=r.structure_json,
        targets_json=r.targets_json,
        total_distance_km=r.total_distance_km,
        total_duration_s_est=r.total_duration_s_est,
        notes_md=r.notes_md,
        completed_activity_id=r.completed_activity_id,
    )

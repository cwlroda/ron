"""Plan history + claude_code_runs introspection."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from ..db.models import ClaudeCodeRun, PlanEvent, TrainingPlanVersion
from ..db.session import session_scope

router = APIRouter()


class PlanHistoryEntry(BaseModel):
    plan_version_id: int
    version: int
    generated_at: datetime
    trigger_event_id: int | None
    trigger_type: str | None
    rationale_md: str
    is_active: bool
    validation_passed: bool


class RunRow(BaseModel):
    id: int
    run_id: str
    trigger_type: str
    started_at: datetime
    ended_at: datetime | None
    exit_code: int | None
    total_cost_usd: float | None
    num_turns: int | None
    validation_passed: bool
    error_md: str | None
    stream_json_path: str | None
    result_json_path: str | None


@router.get("/history/plans", response_model=list[PlanHistoryEntry])
def list_plans() -> list[PlanHistoryEntry]:
    with session_scope() as s:
        pvs = (
            s.execute(select(TrainingPlanVersion).order_by(TrainingPlanVersion.generated_at.desc()))
            .scalars()
            .all()
        )
        out: list[PlanHistoryEntry] = []
        for pv in pvs:
            tt = None
            if pv.trigger_event_id is not None:
                ev = s.get(PlanEvent, pv.trigger_event_id)
                tt = ev.type if ev else None
            out.append(
                PlanHistoryEntry(
                    plan_version_id=pv.id,
                    version=pv.version,
                    generated_at=pv.generated_at,
                    trigger_event_id=pv.trigger_event_id,
                    trigger_type=tt,
                    rationale_md=pv.rationale_md,
                    is_active=pv.is_active,
                    validation_passed=pv.validation_passed,
                )
            )
        return out


@router.get("/history/runs", response_model=list[RunRow])
def list_runs(limit: int = 50) -> list[RunRow]:
    with session_scope() as s:
        rows = (
            s.execute(
                select(ClaudeCodeRun).order_by(ClaudeCodeRun.started_at.desc()).limit(limit)
            )
            .scalars()
            .all()
        )
        return [
            RunRow(
                id=r.id,
                run_id=r.run_id,
                trigger_type=r.trigger_type,
                started_at=r.started_at,
                ended_at=r.ended_at,
                exit_code=r.exit_code,
                total_cost_usd=r.total_cost_usd,
                num_turns=r.num_turns,
                validation_passed=r.validation_passed,
                error_md=r.error_md,
                stream_json_path=r.stream_json_path,
                result_json_path=r.result_json_path,
            )
            for r in rows
        ]


@router.get("/history/plans/{plan_version_id}/diff", response_model=dict[str, Any])
def diff_plan(plan_version_id: int) -> dict[str, Any]:
    """Naive diff: counts of (added/removed/changed sessions) between this
    version and its predecessor for the same goal."""
    with session_scope() as s:
        pv = s.get(TrainingPlanVersion, plan_version_id)
        if pv is None:
            return {"error": "not found"}
        prev = s.execute(
            select(TrainingPlanVersion)
            .where(TrainingPlanVersion.goal_id == pv.goal_id)
            .where(TrainingPlanVersion.version == pv.version - 1)
        ).scalar_one_or_none()
        if prev is None:
            return {"is_first": True, "added": 0, "removed": 0, "changed": 0}

        cur = pv.full_plan_json.get("sessions", [])
        prv = prev.full_plan_json.get("sessions", [])
        cur_by_date = {s["date_local"]: s for s in cur}
        prv_by_date = {s["date_local"]: s for s in prv}
        added = [d for d in cur_by_date if d not in prv_by_date]
        removed = [d for d in prv_by_date if d not in cur_by_date]
        changed = [
            d
            for d in cur_by_date
            if d in prv_by_date and cur_by_date[d] != prv_by_date[d]
        ]
        return {
            "is_first": False,
            "added": len(added),
            "removed": len(removed),
            "changed": len(changed),
            "added_dates": added[:10],
            "removed_dates": removed[:10],
            "changed_dates": changed[:10],
        }

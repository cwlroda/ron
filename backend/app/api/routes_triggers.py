"""Manual trigger endpoints (morning_check, pause, resume, auto_pause)."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from ..coach import triggers
from ..schemas.plan import TriggerResponse

router = APIRouter()


class PauseRequest(BaseModel):
    reason: str | None = None


@router.post("/triggers/morning_check", response_model=TriggerResponse)
def morning_check() -> TriggerResponse:
    inv = triggers.morning_check()
    return TriggerResponse(
        plan_event_id=inv.plan_event_id,
        claude_code_run_id=inv.claude_code_run_id,
        plan_version_id=inv.plan_version_id,
        validation_passed=inv.validation_passed,
        error_md=inv.error_md,
    )


@router.post("/pause", response_model=TriggerResponse)
def pause(payload: PauseRequest | None = None) -> TriggerResponse:
    inv = triggers.pause(reason=(payload.reason if payload else None))
    return TriggerResponse(
        plan_event_id=inv.plan_event_id,
        claude_code_run_id=inv.claude_code_run_id,
        plan_version_id=inv.plan_version_id,
        validation_passed=inv.validation_passed,
        error_md=inv.error_md,
    )


@router.post("/resume", response_model=TriggerResponse)
def resume(payload: PauseRequest | None = None) -> TriggerResponse:
    inv = triggers.resume(reason=(payload.reason if payload else None))
    return TriggerResponse(
        plan_event_id=inv.plan_event_id,
        claude_code_run_id=inv.claude_code_run_id,
        plan_version_id=inv.plan_version_id,
        validation_passed=inv.validation_passed,
        error_md=inv.error_md,
    )


@router.post("/triggers/auto_pause_check", response_model=dict)
def auto_pause_check() -> dict:
    """Run the auto-pause matcher. Returns a summary; only fires the trigger if
    2+ consecutive misses are confirmed."""
    from ..coach.auto_pause import run_auto_pause_check

    return run_auto_pause_check()

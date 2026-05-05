"""Coach subprocess orchestrator.

For every coaching call:
  1. Mint a run_id; create ``runs/<run_id>/``.
  2. Render the prompt and write it to ``prompt.txt``.
  3. Build a per-run ``.mcp-config.json`` referencing both the Garmin MCP and
     our local read-only ``rondb`` MCP.
  4. Spawn the coach subprocess (``claude -p`` in real mode, ``app.coach.fake``
     in fake mode), with ``RESULT_PATH`` injected.
  5. Stream NDJSON to ``stream.jsonl``; capture the final ``result`` event for
     cost / turns / session_id.
  6. Read ``result.json``, validate against ``CoachResponse``, run the 18
     invariants. On failure, retry once, resuming the same Claude session via
     ``--resume <session_id>`` so the coach has full context. Persist BOTH
     ``claude_code_runs`` rows.
  7. Persist ``training_plan_versions`` + flattened ``training_sessions`` and
     a corresponding ``plan_events`` row.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import orjson
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session as SQLSession

from ..config import REPO_ROOT, settings
from ..db.models import (
    ClaudeCodeRun,
    CostLedgerDaily,
    Goal,
    PlanEvent,
    TrainingPlanVersion,
    TrainingSession,
)
from ..db.session import session_scope
from ..schemas.coach_response import CoachResponse
from ..science.invariants import summary as invariant_summary, validate_plan
from .persona import persona_text
from .prompts import PromptContext, render

ALLOWED_TOOLS = ",".join(
    [
        "mcp__garmin__get_daily_health_snapshot",
        "mcp__garmin__get_training_readiness",
        "mcp__rondb__db_query_activities_window",
        "mcp__rondb__db_query_daily_window",
        "mcp__rondb__db_query_user_zones",
        "mcp__rondb__db_query_prior_plan",
        "Read",
        "Write",
        "WebSearch",
        "WebFetch",
    ]
)

MAX_TURNS_BY_TRIGGER = {
    "initial_plan": 40,
    "morning_check": 15,
    "reschedule": 10,
    "pause": 3,
    "resume": 30,
    "auto_pause": 3,
}


# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------


@dataclass
class CoachInvocation:
    run_id: str
    plan_event_id: int
    claude_code_run_id: int
    plan_version_id: int | None
    validation_passed: bool
    error_md: str | None = None
    response: CoachResponse | None = None


# ---------------------------------------------------------------------------
# Run-dir scaffolding
# ---------------------------------------------------------------------------


def _new_run_dir() -> tuple[str, Path]:
    run_id = uuid.uuid4().hex[:16]
    d = settings().runs_dir / run_id
    d.mkdir(parents=True, exist_ok=True)
    return run_id, d


def _write_mcp_config(run_dir: Path) -> Path:
    """Write a per-run .mcp-config.json. We always wire in `rondb`; we wire in
    `garmin` only if credentials are present.

    Note: the ``rondb`` server is launched with the same Python interpreter we
    were started with, so it inherits the same uv-managed venv.
    """
    cfg: dict[str, Any] = {"mcpServers": {}}
    cfg["mcpServers"]["rondb"] = {
        "command": sys.executable,
        "args": ["-m", "app.db_mcp.server"],
        "env": {
            "RON_DB_PATH": str(settings().ron_db_path),
            "PYTHONPATH": str(REPO_ROOT / "backend"),
        },
    }
    s = settings()
    if s.garmin_email and s.garmin_password:
        cfg["mcpServers"]["garmin"] = {
            "command": "npx",
            "args": ["-y", "@nicolasvegam/garmin-connect-mcp"],
            "env": {
                "GARMIN_EMAIL": s.garmin_email,
                "GARMIN_PASSWORD": s.garmin_password,
            },
        }
    out = run_dir / ".mcp-config.json"
    out.write_text(json.dumps(cfg, indent=2))
    return out


# ---------------------------------------------------------------------------
# Subprocess args
# ---------------------------------------------------------------------------


def _build_argv(
    *,
    run_dir: Path,
    mcp_config: Path,
    max_turns: int,
    resume_session_id: str | None,
    goal: dict[str, Any],
) -> tuple[list[str], dict[str, str]]:
    """Construct argv + env for the coach subprocess.

    In fake mode this returns ``[python, -m, app.coach.fake, ...]``. In real
    mode it returns ``[claude, -p, ...]``. Both honor ``RESULT_PATH``.
    """
    cfg = settings()
    env = os.environ.copy()
    env["RESULT_PATH"] = str(run_dir / "result.json")

    if cfg.coach_mode == "fake":
        argv = [
            sys.executable,
            "-m",
            "app.coach.fake",
            "--goal-json",
            json.dumps(goal, default=str),
        ]
        if "race_date" in goal and goal.get("race_date"):
            pass  # FakeCoach uses --start-date if we want; left default = today
        return argv, env

    # Real mode: claude -p
    prompt = (run_dir / "prompt.txt").read_text()
    argv = [
        cfg.claude_bin,
        "-p",
        prompt,
        "--output-format",
        "stream-json",
        "--verbose",
        "--append-system-prompt",
        persona_text(),
        "--mcp-config",
        str(mcp_config),
        "--allowedTools",
        ALLOWED_TOOLS,
        "--max-turns",
        str(max_turns),
        "--permission-mode",
        "acceptEdits",
    ]
    if resume_session_id:
        argv.extend(["--resume", resume_session_id])
    return argv, env


# ---------------------------------------------------------------------------
# Stream consumer
# ---------------------------------------------------------------------------


@dataclass
class StreamSummary:
    final_event: dict[str, Any] | None = None
    session_id: str | None = None
    total_cost_usd: float | None = None
    num_turns: int | None = None
    stop_reason: str | None = None
    lines: int = 0


def _consume_stream(stream_path: Path, proc_stdout) -> StreamSummary:
    summary = StreamSummary()
    with stream_path.open("w") as out:
        for line in proc_stdout:
            out.write(line)
            summary.lines += 1
            try:
                event = orjson.loads(line)
            except orjson.JSONDecodeError:
                continue
            if not isinstance(event, dict):
                continue
            etype = event.get("type")
            if etype == "system" and event.get("subtype") == "init":
                summary.session_id = summary.session_id or event.get("session_id")
            if etype == "result":
                summary.final_event = event
                summary.session_id = event.get("session_id") or summary.session_id
                summary.total_cost_usd = event.get("total_cost_usd")
                summary.num_turns = event.get("num_turns")
                summary.stop_reason = event.get("stop_reason")
    return summary


# ---------------------------------------------------------------------------
# Validation + retry
# ---------------------------------------------------------------------------


def _validate_result(result_path: Path) -> tuple[CoachResponse | None, str | None]:
    if not result_path.exists():
        return None, f"result.json not found at {result_path}"
    try:
        text = result_path.read_text()
    except OSError as exc:
        return None, f"could not read result.json: {exc}"
    try:
        data = orjson.loads(text)
    except orjson.JSONDecodeError as exc:
        return None, f"result.json is not valid JSON: {exc}"
    try:
        plan = CoachResponse.model_validate(data)
    except ValidationError as exc:
        return None, f"schema validation failed:\n{exc}"
    results = validate_plan(plan)
    ok, msg = invariant_summary(results)
    if not ok:
        return plan, msg  # plan parsed, but invariants failed
    return plan, None


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------


def _persist_run(
    s: SQLSession,
    *,
    run_id: str,
    trigger_type: str,
    prompt_hash: str,
    started_at: datetime,
    ended_at: datetime,
    exit_code: int,
    stream_path: Path,
    result_path: Path,
    prompt_path: Path,
    mcp_config_path: Path,
    stream_summary: StreamSummary,
    validation_passed: bool,
    error_md: str | None,
) -> ClaudeCodeRun:
    row = ClaudeCodeRun(
        run_id=run_id,
        trigger_type=trigger_type,
        input_prompt_hash=prompt_hash,
        model=stream_summary.final_event.get("model")
        if stream_summary.final_event
        else None,
        mcp_config_path=str(mcp_config_path),
        started_at=started_at,
        ended_at=ended_at,
        exit_code=exit_code,
        stream_json_path=str(stream_path),
        result_json_path=str(result_path),
        prompt_path=str(prompt_path),
        total_cost_usd=stream_summary.total_cost_usd,
        num_turns=stream_summary.num_turns,
        session_id=stream_summary.session_id,
        validation_passed=validation_passed,
        error_md=error_md,
    )
    s.add(row)
    s.flush()
    # Cost ledger
    if stream_summary.total_cost_usd is not None:
        today = datetime.now(timezone.utc).date()
        existing = s.execute(
            select(CostLedgerDaily).where(CostLedgerDaily.date == today)
        ).scalar_one_or_none()
        if existing is None:
            s.add(
                CostLedgerDaily(
                    date=today, total_usd=stream_summary.total_cost_usd, num_runs=1
                )
            )
        else:
            existing.total_usd += stream_summary.total_cost_usd
            existing.num_runs += 1
    return row


def _persist_plan(
    s: SQLSession, *, goal_id: int, plan_event_id: int, response: CoachResponse
) -> int:
    """Insert a new TrainingPlanVersion + flattened TrainingSessions.

    Marks any prior active plan inactive so there is at most one active version
    per goal.
    """
    s.execute(
        update(TrainingPlanVersion)
        .where(TrainingPlanVersion.goal_id == goal_id)
        .values(is_active=False)
    )
    next_version = (
        s.execute(
            select(TrainingPlanVersion)
            .where(TrainingPlanVersion.goal_id == goal_id)
            .order_by(TrainingPlanVersion.version.desc())
            .limit(1)
        ).scalar_one_or_none()
    )
    version = (next_version.version + 1) if next_version else 1

    pv = TrainingPlanVersion(
        goal_id=goal_id,
        version=version,
        trigger_event_id=plan_event_id,
        rationale_md=response.rationale_md,
        feasibility_assessment_md=response.feasibility_assessment.math_md,
        hr_zones_json=response.hr_zones.model_dump(mode="json"),
        pace_zones_json=response.pace_zones.model_dump(mode="json"),
        full_plan_json=response.model_dump(mode="json"),
        is_active=True,
        validation_passed=True,
    )
    s.add(pv)
    s.flush()

    for sess in response.sessions:
        s.add(
            TrainingSession(
                plan_version_id=pv.id,
                date=sess.date_local,
                status="scheduled",
                workout_type=sess.type.value,
                structure_json={
                    "structured_segments": [
                        seg.model_dump(mode="json") for seg in sess.structured_segments
                    ],
                    "intensity_minutes_z3plus": sess.intensity_minutes_z3plus,
                    "fallback_if_low_readiness": sess.fallback_if_low_readiness.model_dump(mode="json")
                    if sess.fallback_if_low_readiness
                    else None,
                },
                targets_json={
                    "env_adjustment": sess.env_adjustment.model_dump(mode="json"),
                },
                total_distance_km=sess.total_distance_km,
                total_duration_s_est=sess.total_duration_s_est,
                notes_md=sess.notes_md,
            )
        )

    return pv.id


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def invoke(
    *,
    trigger: str,
    ctx: PromptContext,
    goal_id: int | None,
    goal: dict[str, Any],
    plan_event_payload: dict[str, Any] | None = None,
) -> CoachInvocation:
    """Run a single coach invocation. Retries once on validation failure."""
    cfg = settings()

    run_id, run_dir = _new_run_dir()
    prompt = render(ctx)
    prompt_path = run_dir / "prompt.txt"
    prompt_path.write_text(prompt)
    prompt_hash = hashlib.sha256(prompt.encode()).hexdigest()
    mcp_cfg = _write_mcp_config(run_dir)
    stream_path = run_dir / "stream.jsonl"
    result_path = run_dir / "result.json"

    max_turns = MAX_TURNS_BY_TRIGGER.get(trigger, 15)

    # --- Audit row up front so even crashes are tracked
    with session_scope() as s:
        ev = PlanEvent(
            type=trigger,
            payload_json=plan_event_payload or {"goal_id": goal_id},
            occurred_at=datetime.now(timezone.utc),
        )
        s.add(ev)
        s.flush()
        plan_event_id = ev.id

    # --- First attempt
    started_at = datetime.now(timezone.utc)
    argv, env = _build_argv(
        run_dir=run_dir,
        mcp_config=mcp_cfg,
        max_turns=max_turns,
        resume_session_id=None,
        goal=goal,
    )
    proc = subprocess.Popen(
        argv,
        cwd=str(run_dir),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    summary1 = _consume_stream(stream_path, proc.stdout)
    proc.wait()
    ended_at = datetime.now(timezone.utc)
    exit_code1 = proc.returncode
    plan, err = _validate_result(result_path)

    with session_scope() as s:
        run_row = _persist_run(
            s,
            run_id=run_id,
            trigger_type=trigger,
            prompt_hash=prompt_hash,
            started_at=started_at,
            ended_at=ended_at,
            exit_code=exit_code1,
            stream_path=stream_path,
            result_path=result_path,
            prompt_path=prompt_path,
            mcp_config_path=mcp_cfg,
            stream_summary=summary1,
            validation_passed=err is None,
            error_md=err,
        )
        first_run_id = run_row.id

    if err is None and plan is not None:
        with session_scope() as s:
            pv_id = (
                _persist_plan(s, goal_id=goal_id, plan_event_id=plan_event_id, response=plan)
                if goal_id is not None
                else None
            )
            s.execute(
                update(PlanEvent)
                .where(PlanEvent.id == plan_event_id)
                .values(claude_code_run_id=first_run_id)
            )
        return CoachInvocation(
            run_id=run_id,
            plan_event_id=plan_event_id,
            claude_code_run_id=first_run_id,
            plan_version_id=pv_id,
            validation_passed=True,
            response=plan,
        )

    # --- Retry once with the validation error appended
    retry_run_id, retry_dir = _new_run_dir()
    retry_prompt = (
        prompt
        + "\n\n---\n## VALIDATION ERROR ON PRIOR ATTEMPT\n\n"
        + (err or "(no error message)")
        + "\n\nFix the issues above and re-emit the JSON to $RESULT_PATH. Do not echo it.\n"
    )
    (retry_dir / "prompt.txt").write_text(retry_prompt)
    retry_prompt_path = retry_dir / "prompt.txt"
    retry_prompt_hash = hashlib.sha256(retry_prompt.encode()).hexdigest()
    retry_mcp = _write_mcp_config(retry_dir)
    retry_stream_path = retry_dir / "stream.jsonl"
    retry_result_path = retry_dir / "result.json"

    started_at2 = datetime.now(timezone.utc)
    argv2, env2 = _build_argv(
        run_dir=retry_dir,
        mcp_config=retry_mcp,
        max_turns=max_turns,
        resume_session_id=summary1.session_id if cfg.coach_mode == "real" else None,
        goal=goal,
    )
    # In real mode we used --resume; the prompt is the *follow-up* message,
    # not the full original prompt. Replace argv slot for the prompt body.
    if cfg.coach_mode == "real" and summary1.session_id:
        # argv2 currently has the full prompt as positional arg; swap it for the
        # follow-up.
        # argv2 layout: [claude, -p, <prompt>, ...]
        argv2[2] = (err or "validation failed; please fix and re-emit JSON.") + "\nWrite to $RESULT_PATH."
    proc2 = subprocess.Popen(
        argv2,
        cwd=str(retry_dir),
        env={**env2, "RESULT_PATH": str(retry_result_path)},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    summary2 = _consume_stream(retry_stream_path, proc2.stdout)
    proc2.wait()
    ended_at2 = datetime.now(timezone.utc)
    plan2, err2 = _validate_result(retry_result_path)

    with session_scope() as s:
        retry_row = _persist_run(
            s,
            run_id=retry_run_id,
            trigger_type=trigger,
            prompt_hash=retry_prompt_hash,
            started_at=started_at2,
            ended_at=ended_at2,
            exit_code=proc2.returncode,
            stream_path=retry_stream_path,
            result_path=retry_result_path,
            prompt_path=retry_prompt_path,
            mcp_config_path=retry_mcp,
            stream_summary=summary2,
            validation_passed=err2 is None,
            error_md=err2,
        )
        retry_run_db_id = retry_row.id
        if err2 is None and plan2 is not None and goal_id is not None:
            pv_id = _persist_plan(
                s, goal_id=goal_id, plan_event_id=plan_event_id, response=plan2
            )
            s.execute(
                update(PlanEvent)
                .where(PlanEvent.id == plan_event_id)
                .values(claude_code_run_id=retry_run_db_id)
            )
        else:
            pv_id = None

    return CoachInvocation(
        run_id=retry_run_id,
        plan_event_id=plan_event_id,
        claude_code_run_id=retry_run_db_id,
        plan_version_id=pv_id,
        validation_passed=err2 is None,
        error_md=err2,
        response=plan2,
    )


def cleanup_old_runs(keep: int = 50) -> None:
    """Optional housekeeping — keep the N most-recent run dirs."""
    runs_dir = settings().runs_dir
    if not runs_dir.exists():
        return
    dirs = sorted(
        (d for d in runs_dir.iterdir() if d.is_dir()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for old in dirs[keep:]:
        shutil.rmtree(old, ignore_errors=True)

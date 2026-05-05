"""Prompt-template assembly.

Templates live in ``prompts/`` as Markdown with ``{{placeholders}}``. We
deliberately don't pull in a full Jinja2 dependency — string substitution is
enough for our needs and keeps the templates plain text for git diffs.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field
from datetime import date as Date
from pathlib import Path
from typing import Any

from ..config import REPO_ROOT, today_sgt

PROMPTS_DIR = REPO_ROOT / "prompts"
TRIGGER_TEMPLATES = {
    "initial_plan": "initial_plan.md",
    "morning_check": "morning_check.md",
    "reschedule": "reschedule.md",
    "pause": "pause.md",
    "resume": "resume.md",
    "auto_pause": "auto_pause.md",
}


@dataclass
class PromptContext:
    trigger: str
    goal_summary: str = ""
    today_local: str = ""
    today_dow: str = ""
    today_session_summary: str = "—"
    yesterday_session_summary: str = "—"
    yesterday_actual_summary: str = "—"
    moved_session_summary: str = "—"
    old_date: str = "—"
    new_date: str = "—"
    paused_at: str = "—"
    pause_reason: str = "—"
    missed_sessions: str = "—"
    extra: dict[str, str] = field(default_factory=dict)

    def render_dict(self, schema_json: str) -> dict[str, str]:
        d = {
            "goal_summary": self.goal_summary,
            "today_local": self.today_local or today_sgt().isoformat(),
            "today_dow": self.today_dow,
            "today_session_summary": self.today_session_summary,
            "yesterday_session_summary": self.yesterday_session_summary,
            "yesterday_actual_summary": self.yesterday_actual_summary,
            "moved_session_summary": self.moved_session_summary,
            "old_date": self.old_date,
            "new_date": self.new_date,
            "paused_at": self.paused_at,
            "pause_reason": self.pause_reason,
            "missed_sessions": self.missed_sessions,
            "response_schema": schema_json,
        }
        d.update(self.extra)
        return d


def _load_template(trigger: str) -> str:
    if trigger not in TRIGGER_TEMPLATES:
        raise ValueError(f"unknown trigger: {trigger}")
    return (PROMPTS_DIR / TRIGGER_TEMPLATES[trigger]).read_text()


def _load_schema_json() -> str:
    schema_path = PROMPTS_DIR / "response_schema.json"
    return schema_path.read_text().strip()


_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


def render(ctx: PromptContext) -> str:
    template = _load_template(ctx.trigger)
    values = ctx.render_dict(_load_schema_json())

    def sub(m: re.Match[str]) -> str:
        key = m.group(1)
        if key not in values:
            return m.group(0)  # leave unfilled placeholders visible
        return str(values[key])

    return _PLACEHOLDER.sub(sub, template)


def goal_summary(goal: dict[str, Any]) -> str:
    """Format a Goal row as a one-paragraph human-readable summary."""
    parts = []
    g_type = goal.get("type")
    if g_type == "time" and goal.get("target_time_s"):
        parts.append(f"target time {int(goal['target_time_s'])} s")
    if goal.get("target_distance_m"):
        parts.append(f"target distance {goal['target_distance_m']/1000:.2f} km")
    if goal.get("race_date"):
        parts.append(f"race date {goal['race_date']}")
    parts.append(f"{goal.get('frequency_per_week', '?')} sessions/wk")
    parts.append(f"on {goal.get('training_days_iso', '?')}")
    parts.append(f"over {goal.get('weeks_total', '?')} weeks")
    return ", ".join(parts)


# ---------------------------------------------------------------------------
# CLI dry-run
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trigger", required=True, choices=list(TRIGGER_TEMPLATES))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    ctx = PromptContext(
        trigger=args.trigger,
        goal_summary="target distance 10.00 km, target time 2400 s, 4 sessions/wk on MO,WE,FR,SU, over 12 weeks",
        today_local=today_sgt().isoformat(),
        today_dow="MO",
    )
    rendered = render(ctx)
    if args.dry_run:
        print(rendered[:2000])
        print(f"\n--- truncated; length {len(rendered)} chars ---")
    if args.out:
        args.out.write_text(rendered)


if __name__ == "__main__":
    main()

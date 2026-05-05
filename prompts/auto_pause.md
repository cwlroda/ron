# Trigger: auto_pause_on_skip

The user has missed two consecutive scheduled sessions without recording a matching Garmin activity. The system has auto-paused the plan. Return a minimal CoachResponse that:
- preserves the existing zones,
- truncates the plan at `today_local - 1` (no future sessions yet),
- sets `coach_notes_md` with a direct, no-flattery note: acknowledge the misses, list possible reasons (illness, travel, life), and instruct the user to confirm the reason via the dashboard before resuming.
- sets `next_review_at.trigger_hint = "resume_after_auto_pause"`.

## Missed sessions
{{missed_sessions}}

## Today
- Local date: **{{today_local}}**

## Output

Write the JSON to ``$RESULT_PATH``.

## Schema

{{response_schema}}

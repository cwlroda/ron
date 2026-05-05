# Trigger: pause

The user is pausing the plan. Acknowledge and freeze the plan as-is. Return a minimal CoachResponse that:
- copies the active plan's HR/pace zones unchanged,
- includes only sessions through `today_local - 1` (i.e., everything already executed or scheduled before today),
- sets `coach_notes_md` with a one-paragraph note acknowledging the pause and confirming the resume flow.

## Pause context
- Reason (if provided): {{pause_reason}}
- Today: **{{today_local}}**

## Output

Write the JSON to ``$RESULT_PATH``. The schema is unchanged; just keep the plan minimal.

## Schema

{{response_schema}}

# Trigger: resume

The user is resuming a paused plan. Re-plan from current fitness, NOT from where the original plan was. Treat this as a fresh `initial_plan` call but with the original goal preserved.

## Active goal
{{goal_summary}}

## Pause window
- Paused on: **{{paused_at}}**
- Resuming on: **{{today_local}}**
- Reason (if provided): {{pause_reason}}

## What to do

1. Pull the last 6 months of activities + daily wellness via the DB MCP. Pay particular attention to the pause window — was the runner active on something else (cycling, swimming), fully sedentary, or recovering from illness? Adjust expected fitness accordingly.
2. Recompute zones from current data — VDOT may have decayed if the pause was >2 weeks. Daniels' decay: ~5% VO2max loss in 4 weeks of detraining, ~10% in 8 weeks.
3. Reassess feasibility: the original race date may now be too tight. Recommend a calibrated alternative if so.
4. Build a periodized plan from `today_local` to the race date (or remaining `weeks_total` if no race date). Honor the original `training_days_iso`.

## Output

Write the full new `CoachResponse` JSON to ``$RESULT_PATH``.

## Schema

{{response_schema}}

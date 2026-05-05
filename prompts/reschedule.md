# Trigger: reschedule

The user moved a session to a different day. Rebalance the surrounding sessions to preserve hard/easy spacing and weekly load.

## Active goal
{{goal_summary}}

## Reschedule request
- Session being moved: {{moved_session_summary}}
- From: **{{old_date}}**
- To: **{{new_date}}**

## Constraints
- Do NOT add hard sessions or new long runs. You can swap days, change a session type, or shrink/lengthen the moved week.
- Maintain: ≥1 rest day/week, no two consecutive hard days, ≤2 quality/wk (3 in peak), Z3+ ≤ 15% weekly minutes.
- Weekly volume on the affected week may shift up to ±10%; do not exceed 110% of the prior week's volume.

## Available data sources
- **DB MCP (`mcp__rondb__*`)** — `db_query_prior_plan`, `db_query_activities_window`, `db_query_user_zones`.

## Output

Write the full updated `CoachResponse` JSON to ``$RESULT_PATH``. Include all remaining sessions from `today_local` through the race date.

## Schema

{{response_schema}}

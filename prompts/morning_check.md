# Trigger: morning_check

It is the morning of a planned training day. Decide whether today's session stands as-is, scales down, scales up, swaps to active recovery, or reschedules — then **regenerate the rest of the plan** to keep weekly load progression, taper timing, and peak placement coherent.

## Active goal
{{goal_summary}}

## Today
- Local date: **{{today_local}}**
- Day of week: **{{today_dow}}**
- Today's planned session: {{today_session_summary}}
- Yesterday's planned session: {{yesterday_session_summary}}
- Yesterday's actual Garmin activity (if any): {{yesterday_actual_summary}}

## Available data sources
- **DB MCP (`mcp__rondb__*`)** — `db_query_activities_window`, `db_query_daily_window`, `db_query_prior_plan`, `db_query_user_zones`.
- **Garmin MCP (narrow)** — `mcp__garmin__get_daily_health_snapshot(date)` and `mcp__garmin__get_training_readiness` for THIS morning's data.
- **Web** — Open-Meteo for today's hourly forecast (use it to set `env_adjustment.dewpoint_c_assumed` for today's session).

## Decision rules
1. Check today's overnight HRV + RHR + sleep score + body battery via the Garmin MCP.
2. Check yesterday's executed session (if any) — was it within ±25% of planned distance and within target HR/pace? Was perceived effort flagged?
3. Apply the readiness override:
   - HRV within ±0.5 SD of personal baseline AND sleep ≥ 6h AND no acute illness → run as planned.
   - HRV < −0.5 SD OR sleep 5–6h OR RHR > +5 bpm → scale down quality to easy, or shorten distance 25%.
   - HRV < −1 SD OR sleep < 5h OR sustained 7-day decline → swap to active recovery or rest.
4. Apply the heat override using today's dewpoint forecast. If dewpoint ≥ 21 °C, today's session needs either a pace penalty OR an HR cap (or both).
5. Regenerate today + every remaining day in the plan so the weekly volume, hard/easy spacing, and taper placement remain coherent. Volumes can shift, but invariants must still hold.

## Output

Write the full updated `CoachResponse` JSON to ``$RESULT_PATH``. The plan should include all sessions from today through the race date / final week. Do not echo it in chat.

## Schema

{{response_schema}}

# Trigger: initial_plan

The runner has just submitted a goal. Build their first periodized training plan.

## Goal
{{goal_summary}}

## Available data sources
- **DB MCP (`mcp__rondb__*`)** — read-only access to the local SQLite. Use this for all historical reads.
  - `db_query_activities_window(start, end)` — running activities with HR / pace / load.
  - `db_query_daily_window(start, end)` — overnight HRV, RHR, sleep, body battery, stress.
  - `db_query_user_zones()` — last known VO2max, LTHR, LT pace, max HR.
  - `db_query_prior_plan()` — returns null on first generation; you can ignore here.
- **Garmin MCP (narrow allowlist)** — `mcp__garmin__get_daily_health_snapshot`, `mcp__garmin__get_training_readiness` for live overnight signals if needed.
- **Web** — `WebFetch`, `WebSearch` for current literature when you need to ground an unusual recommendation.

## Environment
The runner is in Singapore (lat 1.3521, lon 103.8198, Asia/Singapore). Today's local date is **{{today_local}}**.
Fetch the current 7-day weather forecast from Open-Meteo (no API key required):
```
https://api.open-meteo.com/v1/forecast?latitude=1.3521&longitude=103.8198&hourly=temperature_2m,relative_humidity_2m,dew_point_2m,apparent_temperature,precipitation_probability&timezone=Asia%2FSingapore
```
Use the dewpoint to pick the env_adjustment for each session in the first ~10 days; assume 24 °C as the long-run default thereafter.

## What to do (in this order)

1. Pull the runner's last 6 months of activities and daily wellness via the DB MCP.
2. Compute or read the runner's VDOT (from their best recent effort), LTHR, max HR, and resting HR. Cross-check VDOT vs a critical-speed estimate from 2–3 of their hardest recent efforts.
3. Derive HR zones — prefer **Friel LTHR-7** if LTHR is known; fall back to Karvonen HRR-5 (RHR + HRmax) or HRmax-5. Show the math.
4. Derive pace zones — Daniels VDOT (E, M, T, I, R) cross-referenced with critical speed.
5. Assess goal feasibility. Compare required race-pace and weekly volume against current fitness; project achievable improvement over the timeframe (≤6% VO2max gain for trained, ≤15% for novice). If unrealistic, recommend a calibrated alternative; if under-ambitious, stretch it. Set the ``feasibility_assessment.verdict`` accordingly.
6. Build the periodized plan honoring `training_days_iso` and the weeks budget. Use base → build → peak → taper. 80/20 polarized by session count.
7. For each session: total distance/duration, structured segments (warmup → main as reps × distance/time with recovery → cooldown), target HR zone(s), target pace range, target RPE, ``env_adjustment`` reflecting current/expected dewpoint, and a ``fallback_if_low_readiness`` for every quality session.
8. Self-check the plan against the 18 invariants and populate ``invariants_self_check`` honestly. The server will re-validate; lying will only force a retry.

## Output

Write the final JSON conforming to the schema below to ``$RESULT_PATH``. Do not echo it in chat.

## Schema

{{response_schema}}

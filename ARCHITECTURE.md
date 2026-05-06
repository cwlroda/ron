# Ron — Architecture

Single-user, local-only running planner and tracker. The coaching intelligence lives in **Claude Code itself**, invoked headlessly per trigger as an agentic running coach (Coach TzeRons). Everything in this repo is the application _around_ the coach: the database, the orchestration, the trigger system, the API, the frontend, the prompt scaffolding.

This document is the single source of truth for stack choices, schema, subprocess strategy, and deviations from the spec. Update it when those change.

---

## 1. Stack

| Layer | Choice | Rationale |
|---|---|---|
| Backend lang | Python 3.12 | Pydantic v2 doubles as subprocess output validator + DB shapes + API serializer. Excellent ecosystem for the science modules (numpy/scipy if needed). Easy subprocess management. |
| Web framework | FastAPI | Async, OpenAPI for free, native Pydantic integration, single-process is fine for a single-user local app. |
| ORM | SQLAlchemy 2.0 (typed mappings) | Typed `Mapped[T]` plays nicely with Pydantic; mature migration story via Alembic. |
| Migrations | Alembic | Industry default; autogenerate from SQLAlchemy models. |
| Scheduler | APScheduler in-process (cron triggers, `Asia/Singapore`) | Self-contained for a single-user app. README documents `systemd --user` timer alternative for users who close the laptop. |
| Test framework | pytest + freezegun + pytest-asyncio | Readable, frozen-clock support for the auto-pause + scheduler tests. |
| Garmin sync | `garminconnect` (cyberjunky's Python lib, with `curl_cffi` for Cloudflare bypass) — parent-side bulk + cursor-delta | Native MFA prompt + OAuth refresh, ships TLS-impersonation out of the box. We migrated off `garth` after [its deprecation announcement](https://github.com/matin/garth/discussions/222) (Mar 2026, broken by Garmin's TLS fingerprinting). See §5. |
| HTTP client | httpx (async) | Open-Meteo + any future REST. |
| JSON parser | orjson | Stream-json is hot; Pydantic v2 talks orjson natively. |
| Tooling | uv (Python), pnpm (Node), ruff (lint+format), justfile (entry points) | Modern, fast, lockfile-deterministic. |
| Frontend lang | React 18 + TypeScript | Type safety pairs with the OpenAPI contract emitted by FastAPI. |
| Build tool | Vite | Fast dev loop. |
| Styling | Tailwind + shadcn/ui | Restrained primitives, easy to hit the Linear / Things 3 / Fantastical aesthetic without writing CSS for hours. |
| State / fetch | TanStack Query | Cache + invalidation; pairs with the API for sync/morning-check/regen. |
| Calendar | Custom CSS-grid month view (no external calendar lib) | `react-big-calendar` and FullCalendar both fight the visual aesthetic; a 7×6 grid is ~150 LOC. |
| TZ math | `date-fns-tz` | All day-bucketing is `Asia/Singapore`; no raw `Date`. |

## 2. Data flow

```
                                ┌──────────────────────────────────────┐
                                │  Frontend (React + Vite)             │
                                │  ─────────────                       │
                                │  • MonthCalendar                     │
                                │  • DayDetailModal                    │
                                │  • TopBar (sync, morning_check)      │
                                │  • Settings, PlanHistory             │
                                └────────────┬─────────────────────────┘
                                             │ HTTP/JSON (TanStack Query)
                                ┌────────────┴─────────────────────────┐
                                │  FastAPI (backend/app)               │
                                │  ─────────────                       │
                                │  routes_plan / routes_sync /         │
                                │  routes_triggers / routes_settings / │
                                │  routes_history                      │
                                └────┬─────────────────────┬───────────┘
                                     │                     │
                  ┌──────────────────┘                     └──────────────────┐
                  ▼                                                            ▼
   ┌─────────────────────────────┐                              ┌──────────────────────────┐
   │  garmin/sync.py (gconnect)  │                              │  coach/runner.py         │
   │  ──────                     │                              │  ──────                  │
   │  cursor-driven, idempotent  │                              │  spawn `claude -p`       │
   │  bulk + delta into SQLite   │                              │  → reads result.json     │
   └────────┬────────────────────┘                              │  → validates Pydantic    │
            │                                                   │  → invariants            │
            ▼                                                   │  → retry once on fail    │
        ┌────────────────────────────────────────────────────────────────────────────┐
        │                              SQLite (data/ron.db)                          │
        │  garmin_activities  garmin_daily       garmin_user_metrics                 │
        │  goals              training_plan_versions  training_sessions              │
        │  plan_events        claude_code_runs   cost_ledger_daily                   │
        └────────────────────────────────────────────────────────────────────────────┘
                                                                          ▲
                                                                          │ read-only
                                                                          │
                                  ┌────────────────────────────────────┐  │
                                  │  Coach subprocess (`claude -p`)    │  │
                                  │  ──────                            │  │
                                  │  --append-system-prompt persona    │  │
                                  │  --mcp-config { garmin, rondb }    │──┘
                                  │  --allowedTools narrow allowlist   │
                                  │                                    │
                                  │  Tools used:                       │
                                  │   • mcp__rondb__db_query_*  (DB)   │
                                  │   • mcp__garmin__get_daily_health_ │
                                  │     snapshot, get_training_readi.. │
                                  │   • WebSearch / WebFetch (literature
                                  │     + Open-Meteo for SG weather)   │
                                  │   • Write → $RESULT_PATH/result.json│
                                  └────────────────────────────────────┘
```

Every coach invocation produces:
- `runs/<run_id>/prompt.txt` — the assembled prompt
- `runs/<run_id>/stream.jsonl` — full stream-json transcript (audit)
- `runs/<run_id>/result.json` — structured `CoachResponse` payload

…and one row in `claude_code_runs` linking these to the `plan_events` audit row that triggered the call.

## 3. Subprocess ↔ parent communication: option (c) — `result.json` artifact

The subprocess writes its structured payload to a parent-injected `RESULT_PATH` env var, inside a per-run scoped working directory. The parent ALSO captures the full stream-json transcript and parses the final `result` event for `total_cost_usd` / `num_turns` / `session_id` / `stop_reason`.

**Why not (a) — parse the last assistant message?** Brittle: closing pleasantries, markdown fences, trailing tool blocks. Defensive regex hell.

**Why not (b) — local DB-write MCP?** Inverts the trust boundary: a stochastic subprocess gets DB write authority. Hard to test, hard to roll back, muddies the audit log.

**Why (c)?** The contract is explicit: "Write your final JSON to `$RESULT_PATH`. Do not echo it in chat." The parent owns all DB writes. The subprocess is pure with respect to app state. The `result.json` is the contract, the `stream.jsonl` is the audit artifact.

Failure modes:
- `result.json` missing or invalid JSON → retry once with the validation error pinned, resuming the same Claude session via `--resume <session_id>` so the coach has full context.
- Pydantic validation fails → same retry path.
- Server-side invariant validator rejects the plan → same retry path.
- Second failure → persist with `validation_passed=false`, surface raw output + error in the UI.

## 4. Headless invocation

```
claude -p "<assembled prompt>" \
  --output-format stream-json \
  --verbose \
  --append-system-prompt "<Coach TzeRons persona>" \
  --mcp-config <runs/<run_id>/.mcp-config.json> \
  --allowedTools "mcp__garmin__get_daily_health_snapshot,mcp__garmin__get_training_readiness,mcp__rondb__*,Read,Write,WebSearch,WebFetch" \
  --max-turns 40 \
  --permission-mode acceptEdits
```

Notes:
- `--verbose` is required when combining `-p` with `--output-format stream-json`.
- The Garmin MCP allowlist is **narrow** — only today/overnight reads. Everything historical comes from the `rondb` read-only DB MCP (cheaper, faster, more reliable).
- `RESULT_PATH=runs/<run_id>/result.json` is injected via `env=`.
- cwd = `runs/<run_id>/`.

## 5. Garmin sync strategy (deviation from spec)

The spec says "Use https://github.com/Nicolasvegam/garmin-connect-mcp." We do — but only for the narrow live-reads inside the subprocess. **Bulk historical sync runs parent-side via the Python `garminconnect` library** (`cyberjunky/python-garminconnect`, with `curl_cffi` for Cloudflare TLS-fingerprint bypass). Reasons:

1. Nicolasvegam MCP has no internal caching or rate-limiting; bulk-fetching 6 months of data through it would be slow and rate-limit-prone.
2. Its MFA flow is interactive-only via a `readline` prompt with no env-var fallback (see Issue #11). `garminconnect` accepts a `prompt_mfa` callable, caches OAuth tokens to `~/.garminconnect/`, and auto-refreshes the DI token (~18h) using the rotating refresh token (~30d).
3. Each subprocess turn costs subscription quota; pushing all reads through MCP would inflate `num_turns` 5–10×.
4. Coach data freshness is preserved for the reads where it matters: today's overnight HRV / sleep / readiness goes through the live MCP.

**Why `garminconnect`, not `garth`?** `garth` was deprecated in March 2026 ([discussion #222](https://github.com/matin/garth/discussions/222)) after Garmin added Cloudflare TLS fingerprinting that blocks the mobile User-Agent garth relied on. The User-Agent override workaround is unstable (Apr 2026 reports of it failing again as Garmin tightens). `garminconnect` swapped its own garth dependency for a native auth engine that uses `curl_cffi` to impersonate browser TLS fingerprints (Safari/Chrome/Edge), so it survives the fingerprint check.

Plan B if `garminconnect` ever breaks similarly: `nrvim/garmin-givemydata` (bulk-syncs Garmin → local SQLite + 45 MCP tools over the DB). Documented in README. The `GarminClient` Protocol in `backend/app/garmin/client.py` is the swap-out point — only that file changes.

## 6. Database

SQLite at `data/ron.db`. Migrations via Alembic in `backend/app/db/migrations/`. Tables:

| Table | Purpose |
|---|---|
| `garmin_activities` | Activities pulled from Garmin (UTC). Includes `activity_type_normalized` for the auto-pause matcher. |
| `garmin_daily` | Daily wellness rows (resting HR, overnight HRV, sleep, body battery, stress). |
| `garmin_user_metrics` | VO2max, LTHR, lactate threshold pace, max HR with `measured_at` for trend tracking. |
| `goals` | One active goal with type, target, frequency, training_days_iso, weeks. |
| `training_plan_versions` | Each regeneration produces a new row with full plan JSON, rationale, feasibility assessment. |
| `training_sessions` | Flattened per-day sessions; `completed_activity_id` FK → `garmin_activities`. |
| `plan_events` | Append-only audit log of every trigger. |
| `claude_code_runs` | One row per `claude -p` invocation; links to stream-json artifact + cost. |
| `cost_ledger_daily` | Daily aggregation of `total_cost_usd` (accounting only — no cap). |

CTL/ATL/TSB are derived locally in `science/load.py` (Garmin MCP doesn't expose them). `cost_ledger_daily` and `activity_type_normalized` are additions beyond the spec.

## 7. Scheduler & triggers

In-process APScheduler with two cron jobs (`Asia/Singapore` tz):

| Job | Time | What |
|---|---|---|
| `morning_check` | 05:00 daily | Only fires if today is a training day in the active plan. Pulls Garmin since last sync, spawns coach with yesterday's session + today's recovery signals + Open-Meteo forecast. Coach decides keep / scale-down / scale-up / swap / active-recovery, and **regenerates the rest of the plan**. |
| `auto_pause_check` | 23:30 daily | Walks scheduled sessions whose date has passed and matches them against `garmin_activities` within tolerance (activity type ∈ running set; ±25% distance OR ±20 min duration). Two consecutive misses → pause + reason prompt on next dashboard load. |

All the trigger types are also exposed as POST endpoints for manual firing.

## 8. Environmental data

`env_data/open_meteo.py` calls Open-Meteo:

```
https://api.open-meteo.com/v1/forecast?
  latitude=1.3521&longitude=103.8198&
  hourly=temperature_2m,relative_humidity_2m,dew_point_2m,
         apparent_temperature,precipitation_probability,
         wind_speed_10m,uv_index&
  timezone=Asia%2FSingapore
```

Cached 6h. Failure → coach proceeds without `env_adjustment`, notes the gap. Backup: data.gov.sg NEA realtime for haze.

## 9. Spec deviations

1. **Hybrid Garmin sync** (§5).
2. **No cost cap, log only** — per user decision; daily ledger surfaced in TopBar.
3. **Auto-pause after 2 consecutive misses** (per user decision) instead of strict 1-miss-immediate. Tolerances configurable in Settings.
4. **Subprocess returns structured payload via `result.json` artifact** (option c), not "parse last assistant message" (option a). §3.
5. **CTL/ATL/TSB derived locally** in `science/load.py`. Garmin MCP does not expose them.
6. **Read-only DB MCP added** (`backend/app/db_mcp/server.py`) so the subprocess can pull only what it needs.
7. **`invariants_self_check` + `schema_version` + `confidence`** added to the `CoachResponse` schema.
8. **Auth model**: Claude Code subscription, not API key. No `ANTHROPIC_API_KEY` is wired anywhere. `total_cost_usd` (when emitted) is the equivalent-USD accounting figure for subscription usage.

## 10. Stream-json reliability fallback

If a future Claude Code release stops emitting the final `result` event in `--output-format stream-json`, the runner falls back to a one-shot `--output-format json` rerun for cost/turn accounting, while still treating the `result.json` artifact as the structured payload. This is a code path in `coach/runner.py`, not a config toggle — invoked only when the parser doesn't see the `result` line.

## 11. Directory layout

See README §Directory layout for the canonical tree.

## 12. Open items / known risks

- Nicolasvegam MFA prompt sometimes never fires (Issue #11). We sidestep this by doing bulk sync via `garminconnect` and only using the MCP for live overnight reads (which run after a token cache exists).
- Garmin keeps tightening Cloudflare detection. The first line of defence is `curl_cffi`'s TLS impersonation inside `garminconnect`; if that ever stops working, the next options in order of effort are: (1) `nrvim/garmin-givemydata` Plan B sync; (2) Playwright-based browser auth that captures OAuth tokens once and feeds them to `garminconnect` (pattern documented in garth discussion #222 by @salanfe); (3) drop the parent-side library entirely and route all sync through the headless coach subprocess via the Garmin MCP, paying the turn-count premium.
- `claude -p --output-format stream-json` final `result` event behavior is current-as-of-research but undocumented — see §10 fallback.
- Open-Meteo is rate-limited on the free tier; 6h cache should keep us well within bounds for a single user.
- Plan-regen thrashing: server-side invariant validator hard-rejects regenerations that violate "build week ≤ 1.10× prior" vs the currently-active plan.

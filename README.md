# Ron — Personal running planner & tracker

Single-user, local-only running planner. The coaching intelligence lives in **Claude Code itself** (Coach TzeRons), invoked headlessly per trigger with the Garmin Connect MCP, web search, and a tiny read-only DB MCP. The application around it owns the database, orchestration, triggers, API, and a calendar-style frontend.

For architecture decisions, schema, and spec deviations, see [ARCHITECTURE.md](./ARCHITECTURE.md).

---

## Requirements

- macOS or Linux
- Python 3.12+, [uv](https://docs.astral.sh/uv/)
- Node 20+, [pnpm](https://pnpm.io/)
- [Claude Code](https://docs.claude.com/claude-code) installed and logged in via your subscription. No API key required. (`claude` must be on `$PATH`, or override `CLAUDE_BIN` in `.env`.)
- A Garmin Connect account with activities + daily wellness data

## First-time setup

```bash
# 1. Install deps
just install

# 2. Configure
cp .env.example .env
# Fill in GARMIN_EMAIL, GARMIN_PASSWORD. Leave COACH_MODE=fake for the first run.
cp .mcp-config.json.example .mcp-config.json

# 3. Bootstrap Garmin auth (one-time, interactive — handles MFA via stdin prompt)
just bootstrap-mfa

# 4. Initialize the database
just migrate

# 5. Pull the last 6 months of Garmin data
just sync

# 6. Demo end-to-end without spawning a real Claude Code subprocess
just seed-demo

# 7. Start the app
just dev   # FastAPI on :8000, Vite on :5173
```

Open http://localhost:5173. You should see the current month populated with the seeded plan, today highlighted, training days color-banded.

## Going live with the real coach

After verifying the demo:

```bash
# Make sure Claude Code is logged in via your subscription
claude /login   # if you haven't already

# Switch to the real coach
echo "COACH_MODE=real" >> .env

# Restart the app, then click "Run morning check" in the TopBar
```

Each headless coach call writes:
- `runs/<run_id>/prompt.txt` — the assembled prompt
- `runs/<run_id>/stream.jsonl` — full Claude Code stream-json transcript
- `runs/<run_id>/result.json` — the structured plan response

…and a `claude_code_runs` row pointing at all three.

## Manual triggers

| Action | Endpoint | UI button |
|---|---|---|
| Sync Garmin | `POST /sync` | "Sync Garmin" |
| Initial plan | `POST /goals` (then auto-fires `triggers.initial_plan`) | onboarding form |
| Morning check | `POST /triggers/morning_check` | "Run morning check" |
| Reschedule a session | `POST /sessions/{id}/reschedule` | drag-drop (or detail modal) |
| Pause / resume | `POST /pause` / `POST /resume` | "Pause / Resume" toggle |
| Auto-pause check | `POST /triggers/auto_pause_check` | (cron 23:30 SGT) |

## Scheduler

In-process APScheduler runs alongside FastAPI:
- `morning_check` at 05:00 SGT every training day
- `auto_pause_check` at 23:30 SGT daily

If you close the laptop and miss runs, a `systemd --user` timer alternative is documented in `ARCHITECTURE.md`. The same logic is exposed via `python -m app.cli morning_check`.

## Garmin MFA notes

`scripts/bootstrap_garmin_mfa.sh` runs `garminconnect` (cyberjunky's library, with `curl_cffi` for Cloudflare TLS-fingerprint bypass) interactively once, caches OAuth tokens to `~/.garminconnect/`, and from then on the app authenticates non-interactively. The DI access token auto-refreshes ~every 18h using the rotating refresh token (~30d validity), so you only need to re-bootstrap if you change your Garmin password or skip syncs for over a month.

We migrated off `garth` after [its deprecation announcement (Mar 2026)](https://github.com/matin/garth/discussions/222) — Garmin's Cloudflare TLS fingerprinting blocks the mobile User-Agent that garth relied on. `garminconnect` impersonates a real browser TLS fingerprint via `curl_cffi`.

If `garminconnect` ever breaks similarly, Plan B is `nrvim/garmin-givemydata` (bulk-syncs Garmin → local SQLite + 45 MCP tools over the DB). The app's `garmin/client.py` is the one place to swap out — the `GarminClient` Protocol keeps everything else stable.

## Development

```bash
just test           # all unit tests + invariant tests
just test-e2e       # end-to-end with FakeCoach
just test-integration   # gated by COACH_MODE=real, calls real Claude Code
just format         # ruff + prettier
just export-schema  # regenerate prompts/response_schema.json from Pydantic
```

## Directory layout

```
ron/
├── ARCHITECTURE.md
├── README.md
├── .env.example
├── .mcp-config.json.example
├── pyproject.toml / justfile / alembic.ini
├── backend/
│   ├── app/
│   │   ├── main.py, config.py
│   │   ├── db/{models,session,migrations}/
│   │   ├── schemas/         # Pydantic — single source of truth for plan shape
│   │   ├── garmin/          # garminconnect wrapper, sync, cache
│   │   ├── science/         # vdot, zones, critical_speed, heat, load, invariants
│   │   ├── coach/           # persona, prompts, runner, triggers, fake
│   │   ├── db_mcp/          # tiny read-only stdio MCP for the subprocess
│   │   ├── env_data/        # Open-Meteo
│   │   ├── api/             # FastAPI routers
│   │   └── scheduler.py
│   └── tests/
├── frontend/                # React + Vite + Tailwind + shadcn/ui
├── prompts/
│   ├── persona.md
│   ├── response_schema.json
│   └── {initial_plan, morning_check, reschedule, pause, resume, auto_pause}.md
├── scripts/
│   ├── bootstrap_garmin_mfa.sh
│   ├── seed_demo.py
│   └── record_real_run.py
├── data/                    # SQLite DB (gitignored)
└── runs/                    # per-run scratch (gitignored)
```

## Coach persona

Coach TzeRons. Direct, evidence-based, refuses to flatter. Grounded in VO2max, lactate threshold, critical speed, the Bannister fitness-fatigue model, CTL/ATL/TSB, Daniels VDOT, Seiler 80/20, HRV-guided training. Actively flags both unrealistic AND under-ambitious goals. Shows the math. No emojis. Full text in `prompts/persona.md`.

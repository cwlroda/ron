#!/usr/bin/env bash
# One-time interactive Garmin auth bootstrap. Logs in via `garth`, prompting for
# MFA on stdin if Garmin asks. Caches OAuth tokens to ~/.garth (or
# $GARMIN_TOKEN_DIR if set) so the app can authenticate non-interactively from
# then on.
set -euo pipefail

cd "$(dirname "$0")/.."

if [[ ! -f .env ]]; then
  echo "Missing .env. Copy .env.example to .env and fill in GARMIN_EMAIL / GARMIN_PASSWORD first." >&2
  exit 1
fi

# shellcheck disable=SC1091
source .env

if [[ -z "${GARMIN_EMAIL:-}" || -z "${GARMIN_PASSWORD:-}" ]]; then
  echo "GARMIN_EMAIL and GARMIN_PASSWORD must be set in .env." >&2
  exit 1
fi

uv run python - <<'PYEOF'
import os
from pathlib import Path

import garth

email = os.environ["GARMIN_EMAIL"]
password = os.environ["GARMIN_PASSWORD"]
token_dir = Path(os.environ.get("GARMIN_TOKEN_DIR") or (Path.home() / ".garth"))
token_dir.mkdir(parents=True, exist_ok=True)

print(f"Logging in as {email}. Garmin may prompt for an MFA code.")
garth.login(email, password)
garth.save(str(token_dir))
print(f"Tokens cached to {token_dir}. From here on, sync runs non-interactively.")
PYEOF

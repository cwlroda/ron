#!/usr/bin/env bash
# One-time interactive Garmin auth bootstrap. Logs in via cyberjunky's
# `garminconnect` library (with curl_cffi for Cloudflare bypass), prompting
# for MFA on stdin if Garmin asks. Caches OAuth tokens to ~/.garminconnect/
# (or $GARMIN_TOKEN_DIR if set) so the app can authenticate non-interactively
# from then on.
#
# Re-run this whenever the OAuth refresh token expires (~30 days of inactivity)
# or after changing your Garmin password.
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

from garminconnect import Garmin

email = os.environ["GARMIN_EMAIL"]
password = os.environ["GARMIN_PASSWORD"]
token_dir = Path(os.environ.get("GARMIN_TOKEN_DIR") or (Path.home() / ".garminconnect"))
token_dir.mkdir(parents=True, exist_ok=True)

print(f"Logging in as {email}. Garmin may prompt for an MFA code on stdin.")
api = Garmin(email, password, prompt_mfa=lambda: input("Garmin MFA code: "))
api.login(str(token_dir))
print(f"Tokens cached to {token_dir}. From here on, sync runs non-interactively.")
PYEOF

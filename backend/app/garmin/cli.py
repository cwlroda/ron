"""``python -m app.garmin.cli sync`` — manual / cron entry point."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..config import REPO_ROOT, settings
from .client import FixtureGarminClient, GarminConnectClient, synthetic_six_months
from .sync import sync


def _build_client():
    cfg = settings()
    if cfg.coach_mode == "fake":
        fixture_path = REPO_ROOT / "backend" / "tests" / "fixtures" / "garmin_6mo.json"
        if not fixture_path.exists():
            from datetime import date

            fixture_path.parent.mkdir(parents=True, exist_ok=True)
            fixture_path.write_text(json.dumps(synthetic_six_months(date.today()), default=str))
        return FixtureGarminClient(fixture_path)
    return GarminConnectClient(cfg.garmin_email, cfg.garmin_password, cfg.garmin_token_dir)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("cmd", choices=["sync"])
    args = parser.parse_args()

    if args.cmd == "sync":
        client = _build_client()
        stats = sync(client)
        print(json.dumps(stats.__dict__, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

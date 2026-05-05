"""Export the CoachResponse Pydantic model as JSON Schema → ``prompts/response_schema.json``.

Run via ``python -m app.schemas.export`` (or ``just export-schema``). The CI
guard ``test_schema_export.py`` re-runs this in-memory and compares against the
checked-in file.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..config import REPO_ROOT
from .coach_response import CoachResponse

OUT_PATH = REPO_ROOT / "prompts" / "response_schema.json"


def render() -> dict:
    return CoachResponse.model_json_schema()


def main() -> None:
    schema = render()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n")
    print(f"wrote {OUT_PATH}")


if __name__ == "__main__":
    main()

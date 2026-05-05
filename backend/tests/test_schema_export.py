"""CI guard: ``prompts/response_schema.json`` must match what Pydantic generates."""

from __future__ import annotations

import json

from app.config import REPO_ROOT
from app.schemas.export import render


def test_response_schema_in_sync() -> None:
    """If this fails, run ``just export-schema`` to regenerate."""
    on_disk = json.loads((REPO_ROOT / "prompts" / "response_schema.json").read_text())
    assert render() == on_disk, (
        "prompts/response_schema.json drifted from CoachResponse Pydantic model. "
        "Regenerate via `just export-schema`."
    )

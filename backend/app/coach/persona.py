"""Coach persona — loaded from ``prompts/persona.md`` once at import time."""

from __future__ import annotations

from functools import cache

from ..config import REPO_ROOT


@cache
def persona_text() -> str:
    return (REPO_ROOT / "prompts" / "persona.md").read_text().strip()

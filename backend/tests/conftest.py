"""Shared pytest fixtures."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_db(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    """Each test gets its own SQLite + runs dir."""
    db_path = tmp_path / "test.db"
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    monkeypatch.setenv("RON_DB_PATH", str(db_path))
    monkeypatch.setenv("RON_RUNS_DIR", str(runs_dir))
    monkeypatch.setenv("COACH_MODE", "fake")

    # Reset cached singletons in app.config and app.db.session
    import app.config as cfg
    import app.db.session as sess

    cfg._settings = None  # type: ignore[attr-defined]
    sess._engine = None  # type: ignore[attr-defined]
    sess._session_factory = None  # type: ignore[attr-defined]

    yield


@pytest.fixture
def fresh_db() -> Iterator[None]:
    """Run alembic migrations against the test DB."""
    from alembic import command
    from alembic.config import Config

    from app.config import REPO_ROOT, settings

    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", settings().db_url)
    command.upgrade(cfg, "head")
    yield

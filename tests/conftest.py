"""Shared test fixtures."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pytest

from jobsearch.db import get_connection, migrate

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def tmp_project(tmp_path: Path) -> Path:
    """A temp directory with real config/ files copied in, usable as a project root."""
    config_src = PROJECT_ROOT / "config"
    config_dst = tmp_path / "config"
    shutil.copytree(config_src, config_dst)
    (tmp_path / "data").mkdir()
    return tmp_path


@pytest.fixture
def tmp_db(tmp_path: Path):
    """A fresh migrated SQLite connection in a temp file."""
    db_path = tmp_path / "test.db"
    conn = get_connection(db_path)
    migrate(conn)
    yield conn
    conn.close()

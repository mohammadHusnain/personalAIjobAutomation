"""Smoke tests for the CLI commands."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def run_cli(*args: str, cwd: str | Path | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": str(PROJECT_ROOT)}
    return subprocess.run(
        [sys.executable, "-m", "jobsearch", *args],
        capture_output=True,
        text=True,
        cwd=str(cwd or PROJECT_ROOT),
        env=env,
    )


class TestInit:
    def test_init_creates_db(self, tmp_project: Path):
        result = run_cli("init", cwd=tmp_project)
        assert result.returncode == 0
        assert "Initialized" in result.stdout
        assert (tmp_project / "data" / "jobsearch.db").exists()

    def test_init_reports_sources(self, tmp_project: Path):
        result = run_cli("init", cwd=tmp_project)
        assert "Sources:" in result.stdout
        assert "registered" in result.stdout

    def test_init_idempotent(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli("init", cwd=tmp_project)
        assert result.returncode == 0


class TestDoctor:
    def test_doctor_after_init(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli("doctor", cwd=tmp_project)
        assert result.returncode == 0
        assert "passed" in result.stdout.lower()

    def test_doctor_without_init(self, tmp_project: Path):
        result = run_cli("doctor", cwd=tmp_project)
        assert result.returncode == 1
        assert "FAIL" in result.stdout


class TestProfileShow:
    def test_profile_show(self, tmp_project: Path):
        result = run_cli("profile", "show", cwd=tmp_project)
        assert result.returncode == 0
        assert "Product Engineer" in result.stdout
        assert "1.5" in result.stdout

    def test_profile_show_has_skills(self, tmp_project: Path):
        result = run_cli("profile", "show", cwd=tmp_project)
        assert "React" in result.stdout
        assert "Node.js" in result.stdout


class TestStubs:
    @pytest.mark.parametrize("cmd", ["discover", "research", "prepare", "review", "record", "track", "sources"])
    def test_stub_commands(self, cmd: str, tmp_project: Path):
        result = run_cli(cmd, cwd=tmp_project)
        assert result.returncode == 0
        assert "not yet implemented" in result.stdout


class TestHelp:
    def test_no_command_shows_help(self):
        result = run_cli()
        assert result.returncode == 0
        assert "Available commands" in result.stdout or "usage" in result.stdout.lower()

    def test_help_flag(self):
        result = run_cli("--help")
        assert result.returncode == 0
        assert "init" in result.stdout
        assert "doctor" in result.stdout

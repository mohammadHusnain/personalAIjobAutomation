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


class TestDiscover:
    def test_discover_help(self, tmp_project: Path):
        result = run_cli("discover", "--help", cwd=tmp_project)
        assert result.returncode == 0
        assert "--source" in result.stdout
        assert "--dry-run" in result.stdout

    def test_discover_dry_run(self, tmp_project: Path):
        # --source rozee: a browse-only source, so the test makes NO network requests
        # (the temp project has no cache; a full discover would hit every live source).
        run_cli("init", cwd=tmp_project)
        result = run_cli("discover", "--dry-run", "--source", "rozee", cwd=tmp_project)
        assert result.returncode == 0
        assert "DRY RUN" in result.stdout


class TestEvalExport:
    def test_eval_export_help(self, tmp_project: Path):
        result = run_cli("eval", "export", "--help", cwd=tmp_project)
        assert result.returncode == 0
        assert "--limit" in result.stdout
        assert "--status" in result.stdout

    def test_eval_export_no_jobs(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli("eval", "export", cwd=tmp_project)
        assert result.returncode == 0
        assert "No unevaluated jobs" in result.stdout


class TestEvalImport:
    def test_eval_import_help(self, tmp_project: Path):
        result = run_cli("eval", "import", "--help", cwd=tmp_project)
        assert result.returncode == 0
        assert "--file" in result.stdout

    def test_eval_import_missing_file(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli("eval", "import", "--file", "nonexistent.json", cwd=tmp_project)
        assert result.returncode == 1
        assert "not found" in result.stderr.lower() or "not found" in result.stdout.lower()

    def test_eval_import_bad_json(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        bad_file = tmp_project / "bad.json"
        bad_file.write_text("not valid json", encoding="utf-8")
        result = run_cli("eval", "import", "--file", str(bad_file), cwd=tmp_project)
        assert result.returncode == 1


class TestRank:
    def test_rank_help(self, tmp_project: Path):
        result = run_cli("rank", "--help", cwd=tmp_project)
        assert result.returncode == 0
        assert "--band" in result.stdout
        assert "--limit" in result.stdout

    def test_rank_no_evals(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli("rank", cwd=tmp_project)
        assert result.returncode == 0
        assert "No evaluated jobs" in result.stdout


class TestResearchAdd:
    def test_research_add_help(self, tmp_project: Path):
        result = run_cli("research", "add", "--help", cwd=tmp_project)
        assert result.returncode == 0
        assert "--company" in result.stdout

    def test_research_add(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli(
            "research", "add",
            "--company", "TestCorp",
            "--website", "https://test.com",
            "--industry", "SaaS",
            cwd=tmp_project,
        )
        assert result.returncode == 0
        assert "Saved" in result.stdout
        assert "TestCorp" in result.stdout


class TestResearchShow:
    def test_research_show_nonexistent(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli("research", "show", "--company", "Nope", cwd=tmp_project)
        assert result.returncode == 1
        assert "not found" in result.stdout.lower()

    def test_research_show_after_add(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        run_cli("research", "add", "--company", "TestCorp", "--industry", "Fintech", cwd=tmp_project)
        result = run_cli("research", "show", "--company", "TestCorp", cwd=tmp_project)
        assert result.returncode == 0
        assert "TestCorp" in result.stdout
        assert "Fintech" in result.stdout


class TestResearchList:
    def test_research_list_empty(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli("research", "list", cwd=tmp_project)
        assert result.returncode == 0
        assert "No companies" in result.stdout

    def test_research_list_help(self, tmp_project: Path):
        result = run_cli("research", "list", "--help", cwd=tmp_project)
        assert result.returncode == 0
        assert "--limit" in result.stdout


class TestTrackSet:
    def test_track_set_help(self, tmp_project: Path):
        result = run_cli("track", "set", "--help", cwd=tmp_project)
        assert result.returncode == 0
        assert "--job" in result.stdout
        assert "--status" in result.stdout

    def test_track_set_nonexistent_job(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli("track", "set", "--job", "nope", "--status", "Shortlisted", cwd=tmp_project)
        assert result.returncode == 1


class TestTrackShow:
    def test_track_show_nonexistent(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli("track", "show", "--job", "nope", cwd=tmp_project)
        assert result.returncode == 1
        assert "not found" in result.stdout.lower()

    def test_track_show_help(self, tmp_project: Path):
        result = run_cli("track", "show", "--help", cwd=tmp_project)
        assert result.returncode == 0
        assert "--job" in result.stdout


class TestTrackFollowUps:
    def test_follow_ups_empty(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli("track", "follow-ups", cwd=tmp_project)
        assert result.returncode == 0
        assert "No jobs pending" in result.stdout

    def test_follow_ups_help(self, tmp_project: Path):
        result = run_cli("track", "follow-ups", "--help", cwd=tmp_project)
        assert result.returncode == 0
        assert "--limit" in result.stdout


class TestPrepare:
    def test_prepare_help(self, tmp_project: Path):
        result = run_cli("prepare", "--help", cwd=tmp_project)
        assert result.returncode == 0
        assert "--job" in result.stdout

    def test_prepare_nonexistent_job(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli("prepare", "--job", "nope", cwd=tmp_project)
        assert result.returncode == 1
        assert "not found" in result.stderr.lower()


class TestReview:
    def test_review_empty_queue(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli("review", cwd=tmp_project)
        assert result.returncode == 0
        assert "empty" in result.stdout.lower()

    def test_review_approve_help(self, tmp_project: Path):
        result = run_cli("review", "approve", "--help", cwd=tmp_project)
        assert result.returncode == 0
        assert "--job" in result.stdout
        assert "--note" in result.stdout

    def test_review_approve_nonexistent(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli("review", "approve", "--job", "nope", "--note", "x", cwd=tmp_project)
        assert result.returncode == 1


class TestRecord:
    def test_record_help(self, tmp_project: Path):
        result = run_cli("record", "--help", cwd=tmp_project)
        assert result.returncode == 0
        assert "--confirmation" in result.stdout
        assert "--channel" in result.stdout

    def test_record_nonexistent(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli("record", "--job", "nope", "--channel", "portal", cwd=tmp_project)
        assert result.returncode == 1


class TestReport:
    def test_report_daily(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli("report", "daily", cwd=tmp_project)
        assert result.returncode == 0
        assert "Daily Digest" in result.stdout
        assert list((tmp_project / "data" / "reports").glob("daily_*.md"))

    def test_report_weekly(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli("report", "weekly", cwd=tmp_project)
        assert result.returncode == 0
        assert "Weekly Summary" in result.stdout
        assert list((tmp_project / "data" / "reports").glob("weekly_*.md"))

    def test_report_no_action(self, tmp_project: Path):
        result = run_cli("report", cwd=tmp_project)
        assert result.returncode == 0
        assert "daily|weekly" in result.stdout


class TestSources:
    def test_sources_lists_configured(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli("sources", cwd=tmp_project)
        assert result.returncode == 0
        for name in ["mustakbil", "workable", "rozee", "jobee", "linkedin"]:
            assert name in result.stdout
        assert "browse_only" in result.stdout

    def test_sources_test_help(self, tmp_project: Path):
        result = run_cli("sources", "test", "--help", cwd=tmp_project)
        assert result.returncode == 0
        assert "--source" in result.stdout

    def test_sources_test_browse_only_makes_no_requests(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        result = run_cli("sources", "test", "--source", "linkedin", cwd=tmp_project)
        assert result.returncode == 0
        assert "browse-only" in result.stdout


class TestStubs:
    def test_profile_edit_stub(self, tmp_project: Path):
        result = run_cli("profile", "edit", cwd=tmp_project)
        assert result.returncode == 0
        assert "not yet implemented" in result.stdout


class TestTrackSetGate:
    """QA C1 at the CLI boundary."""

    def _seed(self, project: Path, status: str) -> None:
        import sqlite3
        conn = sqlite3.connect(project / "data" / "jobsearch.db")
        conn.execute("INSERT INTO jobs (job_id, dedup_key, company, title, status) "
                     "VALUES ('g1', 'k|g1', 'Acme', 'Dev', ?)", (status,))
        conn.commit()
        conn.close()

    def test_cannot_approve_via_track_set(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        self._seed(tmp_project, "Preparing")
        result = run_cli("track", "set", "--job", "g1", "--status", "approved", cwd=tmp_project)
        assert result.returncode == 1
        assert "approval gate" in result.stderr
        assert "Preparing" in run_cli("track", "show", "--job", "g1", cwd=tmp_project).stdout

    def test_cannot_mark_applied_via_track_set(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        self._seed(tmp_project, "Approved")
        result = run_cli("track", "set", "--job", "g1", "--status", "Applied", cwd=tmp_project)
        assert result.returncode == 1
        assert "record" in result.stderr

    def test_unknown_status_rejected(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        self._seed(tmp_project, "New")
        result = run_cli("track", "set", "--job", "g1", "--status", "Hired", cwd=tmp_project)
        assert result.returncode == 1
        assert "Unknown status" in result.stderr

    def test_case_insensitive_status(self, tmp_project: Path):
        run_cli("init", cwd=tmp_project)
        self._seed(tmp_project, "New")
        result = run_cli("track", "set", "--job", "g1", "--status", "shortlisted", cwd=tmp_project)
        assert result.returncode == 0
        assert "Shortlisted" in result.stdout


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

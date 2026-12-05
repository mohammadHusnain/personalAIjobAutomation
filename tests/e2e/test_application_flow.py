"""End-to-end: shortlist -> prepare -> approve -> record -> track -> report via the CLI."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def _run_cli(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": str(PROJECT_ROOT)}
    return subprocess.run(
        [sys.executable, "-m", "jobsearch", *args],
        capture_output=True, text=True, cwd=str(cwd), env=env,
    )


def _seed_job(project: Path, job_id: str = "e2ejob000001") -> str:
    conn = sqlite3.connect(project / "data" / "jobsearch.db")
    conn.execute(
        "INSERT INTO jobs (job_id, dedup_key, company, title, location, status, "
        "discovered_at, description_summary) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (job_id, "acme|frontend engineer|lahore", "Acme", "Frontend Engineer",
         "Lahore", "New", "2026-12-04T09:00:00+00:00", "React role"),
    )
    conn.commit()
    conn.close()
    return job_id


class TestApplicationFlowE2E:
    def test_full_pipeline(self, tmp_project: Path):
        assert _run_cli("init", cwd=tmp_project).returncode == 0
        job = _seed_job(tmp_project)

        # Cannot prepare before shortlisting
        r = _run_cli("prepare", "--job", job, cwd=tmp_project)
        assert r.returncode == 1

        assert _run_cli("track", "set", "--job", job, "--status", "Shortlisted",
                        cwd=tmp_project).returncode == 0

        r = _run_cli("prepare", "--job", job, cwd=tmp_project)
        assert r.returncode == 0, r.stderr
        pack = tmp_project / "data" / "packs" / job
        assert (pack / "prompt.json").exists()

        r = _run_cli("review", cwd=tmp_project)
        assert job in r.stdout
        assert "placeholder" in r.stdout

        # Checkpoint 1 blocks the placeholder cover note
        r = _run_cli("review", "approve", "--job", job, "--note", "ok", cwd=tmp_project)
        assert r.returncode == 1
        assert "placeholder" in r.stderr.lower()

        (pack / "cover_note.md").write_text("Dear Acme, ...", encoding="utf-8")
        r = _run_cli("review", "approve", "--job", job, "--note", "Verified facts",
                     cwd=tmp_project)
        assert r.returncode == 0, r.stderr
        assert "Nothing has been sent" in r.stdout

        # No confirmation -> never claimed as Applied
        r = _run_cli("record", "--job", job, "--channel", "portal", cwd=tmp_project)
        assert r.returncode == 0
        assert "NOT marked Applied" in r.stdout

        r = _run_cli("record", "--job", job, "--channel", "portal",
                     "--confirmation", "REF-42", cwd=tmp_project)
        assert r.returncode == 0, r.stderr
        assert "Applied" in r.stdout

        r = _run_cli("track", "show", "--job", job, cwd=tmp_project)
        assert "Status:   Applied" in r.stdout
        for step in ["New -> Shortlisted", "Shortlisted -> Preparing",
                     "Preparing -> Approved", "Approved -> Submission unconfirmed",
                     "Submission unconfirmed -> Applied"]:
            assert step in r.stdout, step

        r = _run_cli("report", "daily", cwd=tmp_project)
        assert r.returncode == 0
        assert "| Applied | 1 |" in r.stdout

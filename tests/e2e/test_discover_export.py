"""End-to-end test: init → insert jobs → export → verify files."""

from __future__ import annotations

import csv
import os
import subprocess
import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook

from jobsearch.config import load_config
from jobsearch.db import get_connection, insert_job, migrate
from jobsearch.exporters import EXPORT_COLUMNS
from jobsearch.models import Job

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def _make_job(job_id: str, company: str, title: str, location: str = "Lahore") -> Job:
    return Job(
        job_id=job_id,
        dedup_key=f"{company.lower()}|{title.lower()}|{location.lower()}",
        company=company,
        title=title,
        location=location,
        work_mode="On-site",
        experience_range="0-2 years",
        key_skills="Python",
        salary="",
        posted_date="2026-01-15",
        discovered_at="2026-12-01T10:00:00Z",
        source="test",
        official_job_url=f"https://example.com/job/{job_id}",
        application_url=f"https://example.com/apply/{job_id}",
        status="New",
        description_summary="Test job.",
    )


def _run_cli(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONPATH": str(PROJECT_ROOT)}
    return subprocess.run(
        [sys.executable, "-m", "jobsearch", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )


@pytest.fixture()
def project_with_jobs(tmp_project: Path) -> Path:
    """tmp_project with init run and 3 jobs inserted."""
    result = _run_cli("init", cwd=tmp_project)
    assert result.returncode == 0, result.stderr

    cfg = load_config(tmp_project)
    conn = get_connection(cfg.db_path)
    migrate(conn)

    for i, (company, title) in enumerate([
        ("Acme Corp", "Frontend Developer"),
        ("Beta Inc", "Backend Engineer"),
        ("Gamma LLC", "Full Stack Dev"),
    ], start=1):
        insert_job(conn, _make_job(f"e2e-{i}", company, title))

    conn.commit()
    conn.close()
    return tmp_project


class TestDiscoverExportE2E:
    def test_export_both_formats(self, project_with_jobs: Path):
        result = _run_cli("export", "--format", "both", cwd=project_with_jobs)
        assert result.returncode == 0, result.stderr
        assert "Exported 3 jobs" in result.stdout

        exports_dir = project_with_jobs / "data" / "exports"
        csv_files = list(exports_dir.glob("*.csv"))
        xlsx_files = list(exports_dir.glob("*.xlsx"))
        assert len(csv_files) == 1
        assert len(xlsx_files) == 1

        with open(csv_files[0], encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        assert len(rows) == 3

        wb = load_workbook(xlsx_files[0])
        ws = wb.active
        assert ws.max_row == 4  # header + 3 data rows

    def test_export_csv_only(self, project_with_jobs: Path):
        result = _run_cli("export", "--format", "csv", cwd=project_with_jobs)
        assert result.returncode == 0
        assert "CSV:" in result.stdout

        exports_dir = project_with_jobs / "data" / "exports"
        assert len(list(exports_dir.glob("*.csv"))) == 1
        assert len(list(exports_dir.glob("*.xlsx"))) == 0

    def test_export_xlsx_only(self, project_with_jobs: Path):
        result = _run_cli("export", "--format", "xlsx", cwd=project_with_jobs)
        assert result.returncode == 0
        assert "XLSX:" in result.stdout

        exports_dir = project_with_jobs / "data" / "exports"
        assert len(list(exports_dir.glob("*.xlsx"))) == 1
        assert len(list(exports_dir.glob("*.csv"))) == 0

    def test_export_status_filter_no_match(self, project_with_jobs: Path):
        result = _run_cli("export", "--status", "Applied", cwd=project_with_jobs)
        assert result.returncode == 0
        assert "No jobs to export" in result.stdout

    def test_export_status_filter_match(self, project_with_jobs: Path):
        result = _run_cli("export", "--status", "New", cwd=project_with_jobs)
        assert result.returncode == 0
        assert "Exported 3 jobs" in result.stdout

"""Tests for CSV exporter."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from jobsearch.exporters import EXPORT_COLUMNS
from jobsearch.exporters.csv_export import export_csv
from jobsearch.models import Job


def _make_job(**overrides) -> Job:
    defaults = {
        "job_id": "abc123",
        "dedup_key": "acme|dev|lahore",
        "company": "Acme Corp",
        "title": "Software Developer",
        "location": "Lahore",
        "work_mode": "On-site",
        "experience_range": "0-2 years",
        "key_skills": "Python, SQL",
        "salary": "",
        "posted_date": "2026-01-15",
        "discovered_at": "2026-12-01T10:00:00Z",
        "source": "greenhouse",
        "official_job_url": "https://example.com/job/1",
        "application_url": "https://example.com/apply/1",
        "status": "New",
        "description_summary": "Build web apps.",
    }
    defaults.update(overrides)
    return Job(**defaults)


class TestCsvExport:
    def test_creates_file(self, tmp_path: Path):
        jobs = [_make_job()]
        path = export_csv(jobs, tmp_path)
        assert path.exists()
        assert path.suffix == ".csv"

    def test_correct_headers(self, tmp_path: Path):
        jobs = [_make_job()]
        path = export_csv(jobs, tmp_path)
        with open(path, encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            headers = next(reader)
        assert headers == EXPORT_COLUMNS

    def test_data_rows_match(self, tmp_path: Path):
        jobs = [
            _make_job(job_id="j1", company="Alpha"),
            _make_job(job_id="j2", company="Beta"),
        ]
        path = export_csv(jobs, tmp_path)
        with open(path, encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        assert len(rows) == 2
        assert rows[0]["company"] == "Alpha"
        assert rows[1]["company"] == "Beta"

    def test_utf8_bom(self, tmp_path: Path):
        jobs = [_make_job()]
        path = export_csv(jobs, tmp_path)
        raw = path.read_bytes()
        assert raw[:3] == b"\xef\xbb\xbf"

    def test_unicode_handling(self, tmp_path: Path):
        jobs = [_make_job(company="ٹیسٹ کمپنی")]
        path = export_csv(jobs, tmp_path)
        with open(path, encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        assert rows[0]["company"] == "ٹیسٹ کمپنی"

    def test_empty_list_header_only(self, tmp_path: Path):
        path = export_csv([], tmp_path)
        with open(path, encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
        assert len(lines) == 1  # header only

    def test_custom_filename(self, tmp_path: Path):
        jobs = [_make_job()]
        path = export_csv(jobs, tmp_path, filename="custom.csv")
        assert path.name == "custom.csv"


class TestFormulaInjection:
    """QA M5: untrusted job text must not become a live spreadsheet formula."""

    def test_csv_neutralises_formula_prefixes(self, tmp_path):
        import csv
        from jobsearch.models import Job
        job = Job(job_id="j1", dedup_key="k", company="=HYPERLINK(\"http://evil\")",
                  title="+cmd|' /C calc'!A0", description_summary="@SUM(1+1)")
        path = export_csv([job], tmp_path)
        with open(path, encoding="utf-8-sig", newline="") as f:
            row = next(csv.DictReader(f))
        assert row["company"].startswith("'=")
        assert row["title"].startswith("'+")
        assert row["description_summary"].startswith("'@")

"""Tests for XLSX exporter."""

from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import load_workbook

from jobsearch.exporters import EXPORT_COLUMNS
from jobsearch.exporters.xlsx_export import export_xlsx, _display_header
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


class TestXlsxExport:
    def test_creates_file(self, tmp_path: Path):
        jobs = [_make_job()]
        path = export_xlsx(jobs, tmp_path)
        assert path.exists()
        assert path.suffix == ".xlsx"

    def test_headers_match(self, tmp_path: Path):
        jobs = [_make_job()]
        path = export_xlsx(jobs, tmp_path)
        wb = load_workbook(path)
        ws = wb.active
        headers = [ws.cell(row=1, column=i).value for i in range(1, len(EXPORT_COLUMNS) + 1)]
        expected = [_display_header(c) for c in EXPORT_COLUMNS]
        assert headers == expected

    def test_data_rows(self, tmp_path: Path):
        jobs = [
            _make_job(job_id="j1", company="Alpha"),
            _make_job(job_id="j2", company="Beta"),
        ]
        path = export_xlsx(jobs, tmp_path)
        wb = load_workbook(path)
        ws = wb.active
        assert ws.max_row == 3  # header + 2 data rows
        company_col = EXPORT_COLUMNS.index("company") + 1
        assert ws.cell(row=2, column=company_col).value == "Alpha"
        assert ws.cell(row=3, column=company_col).value == "Beta"

    def test_url_hyperlinks(self, tmp_path: Path):
        jobs = [_make_job(official_job_url="https://example.com/job/1")]
        path = export_xlsx(jobs, tmp_path)
        wb = load_workbook(path)
        ws = wb.active
        url_col = EXPORT_COLUMNS.index("official_job_url") + 1
        cell = ws.cell(row=2, column=url_col)
        assert cell.hyperlink is not None

    def test_frozen_panes(self, tmp_path: Path):
        jobs = [_make_job()]
        path = export_xlsx(jobs, tmp_path)
        wb = load_workbook(path)
        ws = wb.active
        assert ws.freeze_panes == "A2"

    def test_auto_filter(self, tmp_path: Path):
        jobs = [_make_job()]
        path = export_xlsx(jobs, tmp_path)
        wb = load_workbook(path)
        ws = wb.active
        assert ws.auto_filter.ref is not None

    def test_empty_list(self, tmp_path: Path):
        path = export_xlsx([], tmp_path)
        wb = load_workbook(path)
        ws = wb.active
        assert ws.max_row == 1  # header only


class TestFormulaInjection:
    """QA M5: openpyxl turns '=...' strings into formulas unless neutralised."""

    def test_xlsx_cells_are_not_formulas(self, tmp_path):
        from openpyxl import load_workbook
        from jobsearch.models import Job
        job = Job(job_id="j1", dedup_key="k", company="=1+1", title="-2+3")
        path = export_xlsx([job], tmp_path)
        ws = load_workbook(path).active
        for cell in ws[2]:
            assert cell.data_type != "f", cell.value
        assert ws["B2"].value == "'=1+1"

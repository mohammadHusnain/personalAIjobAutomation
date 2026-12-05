"""XLSX exporter for discovered jobs."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Sequence

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

if TYPE_CHECKING:
    from jobsearch.models import Job

_COL_WIDTHS: dict[str, int] = {
    "job_id": 14,
    "company": 25,
    "title": 35,
    "location": 18,
    "work_mode": 14,
    "experience_range": 16,
    "key_skills": 30,
    "salary": 16,
    "posted_date": 14,
    "discovered_at": 22,
    "source": 14,
    "official_job_url": 40,
    "application_url": 40,
    "status": 12,
    "description_summary": 50,
}

_URL_COLUMNS = {"official_job_url", "application_url"}

_HEADER_FILL = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
_HEADER_FONT = Font(bold=True, color="FFFFFF")
_LINK_FONT = Font(color="0563C1", underline="single")


def _display_header(col: str) -> str:
    return col.replace("_", " ").title()


def export_xlsx(
    jobs: Sequence[Job],
    output_dir: Path,
    filename: str | None = None,
) -> Path:
    """Export jobs to an XLSX file with formatting. Returns the path to the written file."""
    from jobsearch.exporters import EXPORT_COLUMNS, safe_cell

    output_dir.mkdir(parents=True, exist_ok=True)

    if filename is None:
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        filename = f"jobs_export_{ts}.xlsx"

    path = output_dir / filename

    wb = Workbook()
    ws = wb.active
    ws.title = "Jobs"

    for col_idx, col_name in enumerate(EXPORT_COLUMNS, start=1):
        cell = ws.cell(row=1, column=col_idx, value=_display_header(col_name))
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center")
        letter = ws.cell(row=1, column=col_idx).column_letter
        ws.column_dimensions[letter].width = _COL_WIDTHS.get(col_name, 18)

    for row_idx, job in enumerate(jobs, start=2):
        d = job.to_dict()
        for col_idx, col_name in enumerate(EXPORT_COLUMNS, start=1):
            value = d.get(col_name, "")
            cell = ws.cell(row=row_idx, column=col_idx, value=safe_cell(value))
            if col_name in _URL_COLUMNS and isinstance(value, str) and value.startswith("http"):
                cell.hyperlink = value
                cell.font = _LINK_FONT

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    wb.save(str(path))
    return path

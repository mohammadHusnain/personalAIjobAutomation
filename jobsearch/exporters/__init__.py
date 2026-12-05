"""Job exporters — CSV and XLSX output."""

EXPORT_COLUMNS = [
    "job_id", "company", "title", "location", "work_mode",
    "experience_range", "key_skills", "salary", "posted_date",
    "discovered_at", "source", "official_job_url", "application_url",
    "status", "description_summary",
]

from .csv_export import export_csv
from .xlsx_export import export_xlsx

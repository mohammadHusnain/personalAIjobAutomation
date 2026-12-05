"""Job exporters — CSV and XLSX output."""

EXPORT_COLUMNS = [
    "job_id", "company", "title", "location", "work_mode",
    "experience_range", "key_skills", "salary", "posted_date",
    "discovered_at", "source", "official_job_url", "application_url",
    "status", "description_summary",
]

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value: object) -> object:
    """Neutralise spreadsheet formula injection from untrusted job text."""
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value


from .csv_export import export_csv
from .xlsx_export import export_xlsx

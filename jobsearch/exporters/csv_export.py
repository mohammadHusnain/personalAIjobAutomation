"""CSV exporter for discovered jobs."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Sequence

if TYPE_CHECKING:
    from jobsearch.models import Job


def export_csv(
    jobs: Sequence[Job],
    output_dir: Path,
    filename: str | None = None,
) -> Path:
    """Export jobs to a CSV file. Returns the path to the written file."""
    from jobsearch.exporters import EXPORT_COLUMNS, safe_cell

    output_dir.mkdir(parents=True, exist_ok=True)

    if filename is None:
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        filename = f"jobs_export_{ts}.csv"

    path = output_dir / filename

    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=EXPORT_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for job in jobs:
            writer.writerow({k: safe_cell(v) for k, v in job.to_dict().items()})

    return path

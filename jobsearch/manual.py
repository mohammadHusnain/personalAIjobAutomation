"""User-assisted discovery: add a job from a link (LinkedIn, Indeed, any careers page) or
import a batch (e.g. results Claude fetched through your Indeed connector).

The posting URL is stored, never fetched: LinkedIn and Indeed disallow automated reading.
Every job goes through the same normalization, dedup and eligibility rules as discovery.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlparse

from .db import find_existing_job, insert_job, upsert_source_ref
from .eligibility import REJECTED, UNVERIFIED, evaluate, is_strict
from .models import Job, JobStatus
from .sources.base import RawListing
from .sources.normalize import validate_url
from .sources.transform import raw_to_job

if TYPE_CHECKING:
    import sqlite3
    from .config import Config

_LIMITS = {"title": 200, "company": 200, "location": 200, "work_mode": 20, "experience": 100,
           "posted": 40, "salary": 100, "description": 20_000}
_WORK_MODES = {"", "onsite", "hybrid", "remote"}


class ManualJobError(ValueError):
    """Invalid input for a manually added job."""


def parse_job_link(url: str) -> tuple[str, str]:
    """(source, source_job_id) from a posting URL. Unknown sites -> ('manual', '')."""
    p = urlparse(url)
    host = p.netloc.lower()
    query = parse_qs(p.query)
    if host.endswith("linkedin.com"):
        m = re.search(r"/jobs/view/(?:[^/]*-)?(\d{6,})", p.path)
        job_id = m.group(1) if m else (query.get("currentJobId") or [""])[0]
        return "linkedin", job_id if job_id.isdigit() else ""
    if host.endswith("indeed.com") or ".indeed." in host:
        job_id = (query.get("jk") or query.get("vjk") or [""])[0]
        return "indeed", job_id if re.fullmatch(r"[0-9a-f]{8,32}", job_id or "") else ""
    return "manual", ""


def _clean(entry: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, limit in _LIMITS.items():
        value = entry.get(key, "")
        if value is None:
            value = ""
        if not isinstance(value, (str, int, float)):
            raise ManualJobError(f"{key} must be text")
        value = str(value).strip()
        if len(value) > limit:
            raise ManualJobError(f"{key} is too long (max {limit} characters)")
        out[key] = value
    if not out["title"] or not out["company"]:
        raise ManualJobError("title and company are required")
    out["work_mode"] = out["work_mode"].lower()
    if out["work_mode"] not in _WORK_MODES:
        raise ManualJobError("work_mode must be onsite, hybrid or remote")
    return out


@dataclass
class AddResult:
    job: Job
    created: bool
    decision: str = ""
    reasons: list[str] = field(default_factory=list)


def add_job(
    conn: sqlite3.Connection, config: Config, entry: dict[str, Any], *,
    source: str | None = None, now: datetime | None = None,
) -> AddResult:
    """Validate and store one job. Already known (same id/URL/key) -> returned, not duplicated.

    A job that fails the rules is still stored (status Ineligible) because you added it on
    purpose; it stays out of the main lists and shows why."""
    url = validate_url(str(entry.get("url") or ""))
    if not url:
        raise ManualJobError("a valid http(s) job link is required")
    fields = _clean(entry)
    link_source, link_id = parse_job_link(url)
    src = source or link_source
    if not re.fullmatch(r"[a-z0-9_-]{1,32}", src):
        raise ManualJobError("invalid source name")
    raw = RawListing(
        source_name=src, company_raw=fields["company"], title_raw=fields["title"],
        location_raw=fields["location"], url=url, posted_date_raw=fields["posted"],
        description_raw=fields["description"], work_mode_raw=fields["work_mode"],
        experience_raw=fields["experience"], salary_raw=fields["salary"],
        extra={"source_job_id": str(entry.get("source_job_id") or link_id), "added_by": "user"},
    )
    now = now or datetime.now(timezone.utc)
    job = raw_to_job(raw, config.settings.timezone, now.isoformat())
    existing = find_existing_job(conn, source=job.source, source_job_id=job.source_job_id,
                                 canonical_url=job.canonical_url, dedup_key=job.dedup_key)
    if existing is not None:
        upsert_source_ref(conn, existing.job_id, job.source, job.source_url, now.isoformat())
        return AddResult(job=existing, created=False, decision="existing")

    from .discovery import _safe_pre_score
    from .scoring import job_experience_months
    verdict = evaluate(job, config, now)
    job.role_family, job.country_eligibility = verdict.category, verdict.location_class
    job.eligibility_reason = verdict.summary or "passes all eligibility rules"
    job.experience_months = job_experience_months(job)
    job.pre_score = _safe_pre_score(job, config)
    if is_strict(config) and verdict.decision == REJECTED:
        job.status = JobStatus.Ineligible.value
    elif is_strict(config) and verdict.decision == UNVERIFIED:
        job.status = JobStatus.Unverified.value
    if not insert_job(conn, job):
        raise ManualJobError("could not save the job (it may have just been added)")
    upsert_source_ref(conn, job.job_id, job.source, job.source_url, job.discovered_at)
    return AddResult(job=job, created=True, decision=verdict.decision, reasons=verdict.reasons)


def import_jobs(
    conn: sqlite3.Connection, config: Config, entries: list[Any], *, source: str | None = None,
) -> dict[str, Any]:
    """Add many jobs; invalid entries are reported, not fatal."""
    stats: dict[str, Any] = {"added": 0, "existing": 0, "eligible": 0, "unverified": 0,
                             "rejected": 0, "invalid": 0, "messages": []}
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict):
            stats["invalid"] += 1
            stats["messages"].append(f"entry {i}: not an object")
            continue
        try:
            res = add_job(conn, config, entry, source=source)
        except ManualJobError as exc:
            stats["invalid"] += 1
            stats["messages"].append(f"entry {i}: {exc}")
            continue
        if not res.created:
            stats["existing"] += 1
            continue
        stats["added"] += 1
        stats[{"eligible": "eligible", "unverified": "unverified"}.get(res.decision, "rejected")] += 1
    return stats

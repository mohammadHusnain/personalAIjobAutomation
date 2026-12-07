"""Transform RawListing → Job (PRD §8.3 normalization pipeline)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from jobsearch.models import Job, JobStatus

from .base import RawListing
from .dedup import make_dedup_key
from .normalize import (
    canonicalize_url,
    display_company,
    display_title,
    normalize_location,
    normalize_timestamp,
    sanitize_description,
    validate_url,
)

_SOURCE_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def raw_to_job(raw: RawListing, tz_name: str = "Asia/Karachi", now: str | None = None) -> Job:
    """Convert a RawListing into a fully normalized Job ready for persistence."""
    company = display_company(raw.company_raw)
    title = display_title(raw.title_raw)
    location = normalize_location(raw.location_raw)
    dedup_key = make_dedup_key(raw.company_raw, raw.title_raw, raw.location_raw)
    job_id = uuid.uuid4().hex[:12]
    now = now or datetime.now(timezone.utc).isoformat()

    url = validate_url(raw.url) or ""
    apply_url = validate_url(raw.extra.get("apply_url", raw.url)) or url
    posted_at, precision = normalize_timestamp(raw.posted_date_raw, tz_name)
    posted = _local_date(posted_at, precision, tz_name)
    description = sanitize_description(raw.description_raw)
    source_job_id = str(raw.extra.get("source_job_id") or "").strip()
    if not _SOURCE_ID_RE.match(source_job_id):
        source_job_id = ""

    job = Job(
        job_id=job_id,
        dedup_key=dedup_key,
        company=company,
        title=title,
        role_family="",
        location=location,
        work_mode=raw.work_mode_raw.strip().lower() if raw.work_mode_raw else "",
        country_eligibility="",
        experience_range=raw.experience_raw.strip(),
        key_skills=", ".join(raw.skills_raw) if raw.skills_raw else "",
        salary=raw.salary_raw.strip(),
        posted_date=posted,
        discovered_at=now,
        source=raw.source_name,
        source_url=url,
        official_job_url=url,
        application_url=apply_url,
        description_summary=description,
        status=JobStatus.New.value,
        source_job_id=source_job_id,
        canonical_url=canonicalize_url(url),
        posted_at=posted_at,
        posted_precision=precision,
        last_verified_at=now,
        content_changed_at=now,
    )
    from jobsearch.db import content_hash
    job.content_hash = content_hash(job)
    return job


def _local_date(posted_at: str, precision: str, tz_name: str) -> str:
    """Posting date (YYYY-MM-DD) in the configured timezone, for display and older code."""
    if not posted_at:
        return ""
    from zoneinfo import ZoneInfo
    return datetime.fromisoformat(posted_at).astimezone(ZoneInfo(tz_name)).date().isoformat()

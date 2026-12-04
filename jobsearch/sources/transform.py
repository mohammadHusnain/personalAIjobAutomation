"""Transform RawListing → Job (PRD §8.3 normalization pipeline)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from jobsearch.models import Job, JobStatus

from .base import RawListing
from .dedup import make_dedup_key
from .normalize import (
    display_company,
    display_title,
    normalize_date,
    normalize_location,
    sanitize_description,
    validate_url,
)


def raw_to_job(raw: RawListing) -> Job:
    """Convert a RawListing into a fully normalized Job ready for persistence."""
    company = display_company(raw.company_raw)
    title = display_title(raw.title_raw)
    location = normalize_location(raw.location_raw)
    dedup_key = make_dedup_key(raw.company_raw, raw.title_raw, raw.location_raw)
    job_id = uuid.uuid4().hex[:12]
    now = datetime.now(timezone.utc).isoformat()

    url = validate_url(raw.url) or ""
    apply_url = validate_url(raw.extra.get("apply_url", raw.url)) or url
    posted = normalize_date(raw.posted_date_raw)
    description = sanitize_description(raw.description_raw)

    return Job(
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
    )

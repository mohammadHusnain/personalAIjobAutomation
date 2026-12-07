"""Workable public job widget API adapter (free, no key; robots.txt allows it)."""

from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING, Any

from .base import RawListing, SourceAdapter, describe_error
from .registry import register

if TYPE_CHECKING:
    from jobsearch.config import Config
    from .http_client import HttpClient

logger = logging.getLogger(__name__)

_ACCOUNT_RE = re.compile(r"apply\.workable\.com/(?:api/v1/widget/accounts/)?([A-Za-z0-9_-]+)")
_API_URL = "https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true"


def _extract_accounts(config: Config) -> list[tuple[str, str]]:
    """Return (company_name, account_slug) pairs from career page config."""
    accounts: list[tuple[str, str]] = []
    for page in config.sources.company_career_pages:
        url = page.get("careers_url", "") or ""
        m = _ACCOUNT_RE.search(url)
        if m and m.group(1) not in {"j", "api"}:
            accounts.append((page["name"], m.group(1)))
    return accounts


def _location(job: dict[str, Any]) -> str:
    parts = [job.get("city"), job.get("state"), job.get("country")]
    text = ", ".join(str(p) for p in parts if p)
    if job.get("telecommuting"):
        return f"Remote, {text}" if text else "Remote"
    return text


def to_raw_listing(company: str, job: dict[str, Any]) -> RawListing:
    return RawListing(
        source_name="workable",
        company_raw=company,
        title_raw=str(job.get("title", "")),
        location_raw=_location(job),
        url=str(job.get("url") or job.get("shortlink") or ""),
        posted_date_raw=str(job.get("published_on") or job.get("created_at") or ""),
        description_raw=str(job.get("description") or ""),
        work_mode_raw="remote" if job.get("telecommuting") else "",
        experience_raw=str(job.get("experience") or ""),
        extra={
            "apply_url": str(job.get("application_url") or ""),
            "workable_shortcode": job.get("shortcode", ""),
            "source_job_id": str(job.get("shortcode") or ""),
            "employment_type": job.get("employment_type", ""),
            "department": job.get("department", ""),
        },
    )


@register
class WorkableAdapter(SourceAdapter):
    """Fetch jobs from Workable accounts listed in company_career_pages."""

    def __init__(self, *, http_client: HttpClient, config: Config, **kwargs: object):
        self._http = http_client
        self._accounts = _extract_accounts(config)

    @property
    def name(self) -> str:
        return "workable"

    def available(self) -> bool:
        return len(self._accounts) > 0

    async def fetch(self) -> list[RawListing]:
        listings: list[RawListing] = []
        failures: list[str] = []
        for company, slug in self._accounts:
            try:
                body = await self._http.get(
                    _API_URL.format(slug=slug), "workable", cache_category="boards"
                )
                data = json.loads(body)
                jobs = data.get("jobs") if isinstance(data, dict) else None
                if not isinstance(jobs, list):
                    raise ValueError("response has no 'jobs' list")
            except Exception as exc:
                failures.append(f"{slug} ({company}): {describe_error(exc)}")
                continue
            listings.extend(to_raw_listing(company, j) for j in jobs if isinstance(j, dict))
            logger.info("Workable '%s': fetched %d jobs", slug, len(jobs))
        return self._finish(listings, failures, attempted=len(self._accounts))

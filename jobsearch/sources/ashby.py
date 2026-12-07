"""Ashby public job board API adapter (free, no key). One request per company board."""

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

_BOARD_RE = re.compile(
    r"(?:jobs\.ashbyhq\.com|api\.ashbyhq\.com/posting-api/job-board)/([A-Za-z0-9._-]+)"
)
_API_URL = "https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true"


def _extract_boards(config: Config) -> list[tuple[str, str]]:
    """Return (company_name, board_slug) pairs from career page config."""
    boards: list[tuple[str, str]] = []
    for page in config.sources.company_career_pages:
        m = _BOARD_RE.search(page.get("careers_url", "") or "")
        if m:
            boards.append((page["name"], m.group(1)))
    return boards


def _location(job: dict[str, Any]) -> str:
    location = str(job.get("location") or "")
    if not location:
        address = (job.get("address") or {}).get("postalAddress") or {}
        parts = [address.get("addressLocality"), address.get("addressRegion"), address.get("addressCountry")]
        location = ", ".join(str(p) for p in parts if p)
    if job.get("isRemote") and "remote" not in location.lower():
        return f"Remote, {location}" if location else "Remote"
    return location


def _salary(job: dict[str, Any]) -> str:
    comp = job.get("compensation") or {}
    return str(comp.get("compensationTierSummary") or comp.get("scrapeableCompensationSalarySummary") or "")


def to_raw_listing(company: str, job: dict[str, Any]) -> RawListing:
    workplace = str(job.get("workplaceType") or "").lower()
    return RawListing(
        source_name="ashby",
        company_raw=company,
        title_raw=str(job.get("title", "")),
        location_raw=_location(job),
        url=str(job.get("jobUrl") or ""),
        posted_date_raw=str(job.get("publishedAt") or ""),
        description_raw=str(job.get("descriptionHtml") or job.get("descriptionPlain") or ""),
        work_mode_raw="remote" if job.get("isRemote") else workplace,
        salary_raw=_salary(job),
        extra={
            "apply_url": str(job.get("applyUrl") or ""),
            "ashby_id": job.get("id", ""),
            "source_job_id": str(job.get("id") or ""),
            "employment_type": job.get("employmentType", ""),
            "department": job.get("department", ""),
            "team": job.get("team", ""),
        },
    )


@register
class AshbyAdapter(SourceAdapter):
    """Fetch jobs from Ashby boards listed in company_career_pages."""

    def __init__(self, *, http_client: HttpClient, config: Config, **kwargs: object):
        self._http = http_client
        self._boards = _extract_boards(config)

    @property
    def name(self) -> str:
        return "ashby"

    def available(self) -> bool:
        return len(self._boards) > 0

    async def fetch(self) -> list[RawListing]:
        listings: list[RawListing] = []
        failures: list[str] = []
        for company, board in self._boards:
            try:
                body = await self._http.get(
                    _API_URL.format(board=board), "ashby", cache_category="boards"
                )
                data = json.loads(body)
                jobs = data.get("jobs") if isinstance(data, dict) else None
                if not isinstance(jobs, list):
                    raise ValueError("response has no 'jobs' list")
            except Exception as exc:
                failures.append(f"board {board} ({company}): {describe_error(exc)}")
                logger.warning("Ashby board '%s' (%s) failed", board, company, exc_info=True)
                continue
            listed = [j for j in jobs if isinstance(j, dict) and j.get("isListed", True)]
            listings.extend(to_raw_listing(company, j) for j in listed)
            logger.info("Ashby board '%s': fetched %d jobs", board, len(listed))
        return self._finish(listings, failures, attempted=len(self._boards))

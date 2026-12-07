"""Greenhouse public board API adapter (PRD §8 — ats_public/free_api)."""

from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING

from .base import RawListing, SourceAdapter, describe_error
from .registry import register

if TYPE_CHECKING:
    from jobsearch.config import Config
    from .http_client import HttpClient

logger = logging.getLogger(__name__)

_BOARD_RE = re.compile(r"boards\.greenhouse\.io/([a-zA-Z0-9_-]+)")
_API_URL = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"


def _extract_boards(config: Config) -> list[tuple[str, str]]:
    """Return (company_name, board_token) pairs from career page config."""
    boards: list[tuple[str, str]] = []
    for page in config.sources.company_career_pages:
        url = page.get("careers_url", "")
        m = _BOARD_RE.search(url)
        if m:
            boards.append((page["name"], m.group(1)))
        elif page.get("ats_type") == "greenhouse" and url:
            parts = url.rstrip("/").rsplit("/", 1)
            if len(parts) == 2 and parts[1]:
                boards.append((page["name"], parts[1]))
    return boards


@register
class GreenhouseAdapter(SourceAdapter):
    """Fetch jobs from Greenhouse public board API."""

    def __init__(self, *, http_client: HttpClient, config: Config, **kwargs: object):
        self._http = http_client
        self._boards = _extract_boards(config)

    @property
    def name(self) -> str:
        return "greenhouse"

    def available(self) -> bool:
        return len(self._boards) > 0

    async def fetch(self) -> list[RawListing]:
        all_listings: list[RawListing] = []
        failures: list[str] = []
        for company_name, token in self._boards:
            url = _API_URL.format(token=token)
            try:
                body = await self._http.get(
                    url, "greenhouse", cache_category="boards"
                )
                data = json.loads(body)
                jobs = data.get("jobs", [])
                for job in jobs:
                    loc = job.get("location") or {}
                    departments = [
                        d.get("name", "")
                        for d in (job.get("departments") or [])
                        if d.get("name")
                    ]
                    listing = RawListing(
                        source_name="greenhouse",
                        company_raw=company_name,
                        title_raw=job.get("title", ""),
                        location_raw=loc.get("name", ""),
                        url=job.get("absolute_url", ""),
                        # first_published is the posting date; updated_at is only the last
                        # edit, so it is never used as the posted date.
                        posted_date_raw=str(job.get("first_published") or ""),
                        description_raw=job.get("content", ""),
                        extra={
                            "greenhouse_id": job.get("id"),
                            "source_job_id": str(job.get("id") or ""),
                            "updated_at": job.get("updated_at", ""),
                            "departments": departments,
                        },
                    )
                    all_listings.append(listing)
                logger.info(
                    "Greenhouse board '%s': fetched %d jobs", token, len(jobs)
                )
            except Exception as exc:
                failures.append(f"board {token} ({company_name}): {describe_error(exc)}")
                logger.warning(
                    "Greenhouse board '%s' (%s) failed",
                    token, company_name, exc_info=True,
                )
        return self._finish(all_listings, failures, attempted=len(self._boards))

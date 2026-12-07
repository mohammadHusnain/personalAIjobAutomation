"""Remotive public remote-jobs API adapter (free, no key).

Remotive's terms (from the API's own legal notice): fetch at most ~4 times a day, link back to
the Remotive job URL and credit Remotive as the source, don't republish to other job sites.
This adapter makes ONE request per run and goes through the shared cache ('listings' TTL,
12h by default), so it hits Remotive at most twice a day. robots.txt disallows `/*search=`,
so keyword filtering is done locally, never with the API's search parameter.
"""

from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING, Any

from .base import RawListing, SourceAdapter, SourceUnavailableError, describe_error
from .registry import register

if TYPE_CHECKING:
    from jobsearch.config import Config
    from .http_client import HttpClient

logger = logging.getLogger(__name__)

DEFAULT_CATEGORY = "software-dev"
# Remotive's response labels for the software category (the API ignores the category
# parameter on the free tier as of 2026-12-07, so the category is also filtered locally).
_CATEGORY_LABELS = {"software-dev": "Software Development"}
_API_URL = "https://remotive.com/api/remote-jobs?category={category}"


def _has_term(term: str, text: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(term.lower())}(?!\w)", text) is not None


def profile_keywords(config: Config) -> list[str]:
    """Keywords from the candidate profile: target roles plus listed skills."""
    words = list(config.profile.positioning)
    for group in config.profile.skills.values():
        words.extend(group)
    return [w for w in dict.fromkeys(words) if w.strip()]


def matches(job: dict[str, Any], category: str, keywords: list[str]) -> bool:
    """Keep jobs in the requested category, or whose title/tags mention a profile keyword."""
    if job.get("category") == _CATEGORY_LABELS.get(category, category):
        return True
    tags = job.get("tags") or []
    text = f"{job.get('title', '')} {' '.join(str(t) for t in tags)}".lower()
    return any(_has_term(k, text) for k in keywords)


def to_raw_listing(job: dict[str, Any]) -> RawListing:
    region = str(job.get("candidate_required_location") or "").strip()
    tags = [str(t) for t in job.get("tags") or [] if isinstance(t, str)]
    return RawListing(
        source_name="remotive",
        company_raw=str(job.get("company_name", "")),
        title_raw=str(job.get("title", "")),
        location_raw=f"Remote - {region}" if region else "Remote",
        url=str(job.get("url") or ""),
        posted_date_raw=str(job.get("publication_date") or ""),
        description_raw=str(job.get("description") or ""),
        work_mode_raw="remote",
        salary_raw=str(job.get("salary") or ""),
        skills_raw=tags,
        extra={
            "attribution": "Remotive (remotive.com)",
            "remotive_id": job.get("id", ""),
            "source_job_id": str(job.get("id") or ""),
            "job_type": job.get("job_type", ""),
            "candidate_required_location": region,
        },
    )


@register
class RemotiveAdapter(SourceAdapter):
    """Fetch remote jobs from Remotive, filtered to the category and profile keywords."""

    def __init__(
        self,
        *,
        http_client: HttpClient,
        config: Config,
        category: str = DEFAULT_CATEGORY,
        keywords: list[str] | None = None,
        **kwargs: object,
    ):
        self._http = http_client
        self._category = category
        self._keywords = keywords if keywords is not None else profile_keywords(config)

    @property
    def name(self) -> str:
        return "remotive"

    def available(self) -> bool:
        return True

    async def fetch(self) -> list[RawListing]:
        url = _API_URL.format(category=self._category)
        try:
            # Own cache window (settings cache.ttl_hours.remotive, 6h): at most 4 fetches a day
            # however often the refresh runs (Remotive terms).
            body = await self._http.get(url, "remotive", cache_category="remotive")
            data = json.loads(body)
            jobs = data.get("jobs") if isinstance(data, dict) else None
            if not isinstance(jobs, list):
                raise ValueError("response has no 'jobs' list")
        except Exception as exc:
            raise SourceUnavailableError(self.name, describe_error(exc)) from exc
        kept = [j for j in jobs if isinstance(j, dict) and matches(j, self._category, self._keywords)]
        logger.info("Remotive: %d jobs returned, %d match category/keywords", len(jobs), len(kept))
        if jobs and not kept:
            self._warn(f"{len(jobs)} jobs returned but none matched '{self._category}' or profile keywords")
        return [to_raw_listing(j) for j in kept]

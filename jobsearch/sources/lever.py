"""Lever public postings API adapter (PRD §8 — ats_public/free_api)."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from .base import RawListing, SourceAdapter, describe_error
from .registry import register

if TYPE_CHECKING:
    from jobsearch.config import Config
    from .http_client import HttpClient

logger = logging.getLogger(__name__)

_SLUG_RE = re.compile(r"jobs\.lever\.co/([a-zA-Z0-9_-]+)")
_API_URL = "https://api.lever.co/v0/postings/{slug}?mode=json"
# Lever's workplaceType (not categories.commitment, which is "Full-time" etc.).
_LEVER_WORKPLACE = {"remote": "remote", "hybrid": "hybrid", "on-site": "onsite", "onsite": "onsite"}


def _extract_slugs(config: Config) -> list[tuple[str, str]]:
    """Return (company_name, lever_slug) pairs from career page config."""
    slugs: list[tuple[str, str]] = []
    for page in config.sources.company_career_pages:
        url = page.get("careers_url", "")
        m = _SLUG_RE.search(url)
        if m:
            slugs.append((page["name"], m.group(1)))
        elif page.get("ats_type") == "lever" and url:
            parts = url.rstrip("/").rsplit("/", 1)
            if len(parts) == 2 and parts[1]:
                slugs.append((page["name"], parts[1]))
    return slugs


def _epoch_ms_to_iso(ms: int | float) -> str:
    """Convert epoch milliseconds to ISO date string."""
    try:
        dt = datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
        return dt.strftime("%Y-%m-%d")
    except (ValueError, OSError, TypeError):
        return ""


@register
class LeverAdapter(SourceAdapter):
    """Fetch jobs from Lever public postings API."""

    def __init__(self, *, http_client: HttpClient, config: Config, **kwargs: object):
        self._http = http_client
        self._slugs = _extract_slugs(config)

    @property
    def name(self) -> str:
        return "lever"

    def available(self) -> bool:
        return len(self._slugs) > 0

    async def fetch(self) -> list[RawListing]:
        all_listings: list[RawListing] = []
        failures: list[str] = []
        for company_name, slug in self._slugs:
            url = _API_URL.format(slug=slug)
            try:
                body = await self._http.get(
                    url, "lever", cache_category="boards"
                )
                postings = json.loads(body)
                if not isinstance(postings, list):
                    raise ValueError(f"expected a JSON list, got {type(postings).__name__}")
                for posting in postings:
                    cats = posting.get("categories") or {}
                    created_at = posting.get("createdAt", 0)
                    iso_date = _epoch_ms_to_iso(created_at)
                    description = posting.get("descriptionPlain") or posting.get("description", "")
                    listing = RawListing(
                        source_name="lever",
                        company_raw=company_name,
                        title_raw=posting.get("text", ""),
                        location_raw=cats.get("location", ""),
                        url=posting.get("hostedUrl", ""),
                        # Full epoch-ms timestamp (normalized later); fall back to the date.
                        posted_date_raw=str(int(created_at)) if isinstance(created_at, (int, float))
                        and created_at > 0 else iso_date,
                        description_raw=description,
                        work_mode_raw=_LEVER_WORKPLACE.get(
                            str(posting.get("workplaceType") or "").lower(), ""),
                        extra={
                            "lever_id": posting.get("id", ""),
                            "source_job_id": str(posting.get("id") or ""),
                            "apply_url": posting.get("applyUrl", ""),
                        },
                    )
                    all_listings.append(listing)
                logger.info(
                    "Lever slug '%s': fetched %d postings", slug, len(postings)
                )
            except Exception as exc:
                failures.append(f"slug {slug} ({company_name}): {describe_error(exc)}")
                logger.warning(
                    "Lever slug '%s' (%s) failed",
                    slug, company_name, exc_info=True,
                )
        return self._finish(all_listings, failures, attempted=len(self._slugs))

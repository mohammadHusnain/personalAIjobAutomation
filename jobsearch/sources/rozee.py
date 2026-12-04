"""Rozee.pk public pages adapter (PRD §8 — pakistani_portal/public_pages)."""

from __future__ import annotations

import logging
from urllib.parse import quote_plus
from typing import TYPE_CHECKING

from bs4 import BeautifulSoup

from .base import RawListing, SourceAdapter
from .registry import register

if TYPE_CHECKING:
    from jobsearch.config import Config
    from .http_client import HttpClient

logger = logging.getLogger(__name__)

_BASE_URL = "https://www.rozee.pk"

_SELECTORS = {
    "card": "div.job",
    "title": ".job-title a",
    "company": ".company-name",
    "location": ".location",
    "date": ".date",
    "description": ".job-description",
}


@register
class RozeeAdapter(SourceAdapter):
    """Fetch entry-level jobs from Rozee.pk public search pages."""

    def __init__(self, *, http_client: HttpClient, config: Config, **kwargs: object):
        self._http = http_client
        self._queries = [
            quote_plus(role)
            for role in config.profile.positioning[:3]
        ]

    @property
    def name(self) -> str:
        return "rozee"

    def available(self) -> bool:
        return True

    async def fetch(self) -> list[RawListing]:
        all_listings: list[RawListing] = []
        for query in self._queries:
            url = f"{_BASE_URL}/job/jsearch/q/{query}/fc/2"
            try:
                body = await self._http.get(url, "rozee", cache_category="listings")
                listings = self._parse(body)
                all_listings.extend(listings)
                logger.info("Rozee query '%s': found %d listings", query, len(listings))
            except Exception:
                logger.warning("Rozee query '%s' failed", query, exc_info=True)
        return all_listings

    def _parse(self, html: str) -> list[RawListing]:
        soup = BeautifulSoup(html, "html.parser")
        listings: list[RawListing] = []
        for card in soup.select(_SELECTORS["card"]):
            try:
                title_el = card.select_one(_SELECTORS["title"])
                title = title_el.get_text(strip=True) if title_el else ""
                href = title_el.get("href", "") if title_el else ""
                job_url = href if href.startswith("http") else f"{_BASE_URL}{href}" if href else ""

                company_el = card.select_one(_SELECTORS["company"])
                company = company_el.get_text(strip=True) if company_el else ""

                loc_el = card.select_one(_SELECTORS["location"])
                location = loc_el.get_text(strip=True) if loc_el else ""

                date_el = card.select_one(_SELECTORS["date"])
                date_str = date_el.get_text(strip=True) if date_el else ""

                desc_el = card.select_one(_SELECTORS["description"])
                description = desc_el.get_text(strip=True) if desc_el else ""

                if title:
                    listings.append(RawListing(
                        source_name="rozee",
                        company_raw=company,
                        title_raw=title,
                        location_raw=location,
                        url=job_url,
                        posted_date_raw=date_str,
                        description_raw=description,
                    ))
            except Exception:
                logger.debug("Failed to parse a Rozee card", exc_info=True)
        return listings

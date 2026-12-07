"""Recruitee public offers API adapter (free, no key). One request per company subdomain."""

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

_SUBDOMAIN_RE = re.compile(r"https?://([a-z0-9][a-z0-9-]*)\.recruitee\.com", re.IGNORECASE)
_API_URL = "https://{company}.recruitee.com/api/offers/"


def _extract_companies(config: Config) -> list[tuple[str, str]]:
    """Return (company_name, subdomain) pairs from career page config."""
    companies: list[tuple[str, str]] = []
    for page in config.sources.company_career_pages:
        m = _SUBDOMAIN_RE.search(page.get("careers_url", "") or "")
        if m and m.group(1).lower() not in {"www", "careers", "api"}:
            companies.append((page["name"], m.group(1).lower()))
    return companies


def _location(offer: dict[str, Any]) -> str:
    place = ", ".join(str(p) for p in (offer.get("city"), offer.get("country")) if p)
    if offer.get("remote"):
        return f"Remote, {place}" if place else "Remote"
    return place or str(offer.get("location") or "")


def _work_mode(offer: dict[str, Any]) -> str:
    if offer.get("remote"):
        return "remote"
    if offer.get("hybrid"):
        return "hybrid"
    if offer.get("on_site"):
        return "onsite"
    return ""


def _salary(offer: dict[str, Any]) -> str:
    salary = offer.get("salary") or {}
    lo, hi = salary.get("min"), salary.get("max")
    if lo is None and hi is None:
        return ""
    amount = f"{lo}-{hi}" if lo is not None and hi is not None else str(lo if lo is not None else hi)
    period = salary.get("period")
    return " ".join(p for p in [salary.get("currency") or "", amount, f"/ {period}" if period else ""] if p)


def to_raw_listing(company: str, offer: dict[str, Any]) -> RawListing:
    description = "\n".join(
        str(offer.get(k) or "") for k in ("description", "requirements") if offer.get(k)
    )
    return RawListing(
        source_name="recruitee",
        company_raw=str(offer.get("company_name") or company),
        title_raw=str(offer.get("title", "")),
        location_raw=_location(offer),
        url=str(offer.get("careers_url") or ""),
        # Recruitee timestamps look like "2026-11-24 12:11:45 UTC"; keep the date part.
        posted_date_raw=str(offer.get("published_at") or offer.get("created_at") or ""),
        description_raw=description,
        work_mode_raw=_work_mode(offer),
        experience_raw=str(offer.get("experience_code") or "").replace("_", " "),
        salary_raw=_salary(offer),
        skills_raw=[str(t) for t in offer.get("tags") or [] if isinstance(t, str)],
        extra={
            "apply_url": str(offer.get("careers_apply_url") or ""),
            "recruitee_id": offer.get("id", ""),
            "source_job_id": str(offer.get("id") or ""),
            "employment_type": offer.get("employment_type_code", ""),
            "department": offer.get("department", ""),
        },
    )


@register
class RecruiteeAdapter(SourceAdapter):
    """Fetch offers from Recruitee career sites listed in company_career_pages."""

    def __init__(self, *, http_client: HttpClient, config: Config, **kwargs: object):
        self._http = http_client
        self._companies = _extract_companies(config)

    @property
    def name(self) -> str:
        return "recruitee"

    def available(self) -> bool:
        return len(self._companies) > 0

    async def fetch(self) -> list[RawListing]:
        listings: list[RawListing] = []
        failures: list[str] = []
        for company, subdomain in self._companies:
            try:
                body = await self._http.get(
                    _API_URL.format(company=subdomain), "recruitee", cache_category="boards"
                )
                data = json.loads(body)
                offers = data.get("offers") if isinstance(data, dict) else None
                if not isinstance(offers, list):
                    raise ValueError("response has no 'offers' list")
            except Exception as exc:
                failures.append(f"{subdomain} ({company}): {describe_error(exc)}")
                logger.warning("Recruitee '%s' (%s) failed", subdomain, company, exc_info=True)
                continue
            published = [o for o in offers if isinstance(o, dict) and o.get("status", "published") == "published"]
            listings.extend(to_raw_listing(company, o) for o in published)
            logger.info("Recruitee '%s': fetched %d offers", subdomain, len(published))
        return self._finish(listings, failures, attempted=len(self._companies))

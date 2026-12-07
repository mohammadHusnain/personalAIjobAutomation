"""Mustakbil.com adapter (PRD §8 — pakistani_portal/public_pages).

Listing pages (/jobs/pakistan/<city>/<category>) are server-rendered and allowed by
robots.txt; each job detail page carries schema.org JobPosting JSON-LD, which is parsed
instead of brittle CSS selectors. Mustakbil's /jobs/search is withheld from bots, so it is
not used.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from .base import RawListing, SourceAdapter, describe_error
from .registry import register

if TYPE_CHECKING:
    from jobsearch.config import Config
    from .http_client import HttpClient

logger = logging.getLogger(__name__)

_BASE_URL = "https://www.mustakbil.com"
_CATEGORY = "computer-software"
MAX_DETAIL_PAGES = 20

_JOB_LINK_RE = re.compile(r'href="/jobs/job/(\d+)"')
_LD_JSON_RE = re.compile(
    r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S | re.I
)


def parse_listing_ids(html: str) -> list[str]:
    """Unique job ids in page order."""
    return list(dict.fromkeys(_JOB_LINK_RE.findall(html)))


def _find_job_posting(html: str) -> dict[str, Any] | None:
    for block in _LD_JSON_RE.findall(html):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data])
        for item in items:
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                return item
    return None


def _location(posting: dict[str, Any]) -> str:
    locations = posting.get("jobLocation") or []
    if isinstance(locations, dict):
        locations = [locations]
    for loc in locations:
        addr = (loc or {}).get("address") or {}
        parts = [addr.get("addressLocality"), addr.get("addressRegion"), addr.get("addressCountry")]
        text = ", ".join(str(p) for p in parts if p and isinstance(p, str))
        if text:
            return text
    if posting.get("jobLocationType") == "TELECOMMUTE":
        req = posting.get("applicantLocationRequirements") or {}
        if isinstance(req, list):
            req = req[0] if req else {}
        country = req.get("name", "") if isinstance(req, dict) else ""
        return f"Remote, {country}" if country else "Remote"
    return ""


def _experience(posting: dict[str, Any]) -> str:
    req = posting.get("experienceRequirements")
    if isinstance(req, dict):
        months = req.get("monthsOfExperience")
        if isinstance(months, (int, float)) and not isinstance(months, bool):
            return f"{months:g} months"
        return str(req.get("description", "") or "")
    return str(req or "")


def _salary(posting: dict[str, Any]) -> str:
    salary = posting.get("baseSalary")
    if not isinstance(salary, dict):
        return ""
    value = salary.get("value") or {}
    currency = salary.get("currency", "")
    if isinstance(value, dict):
        lo, hi, single = value.get("minValue"), value.get("maxValue"), value.get("value")
        unit = value.get("unitText", "")
        amount = f"{lo}-{hi}" if lo is not None and hi is not None else str(single or lo or hi or "")
        return " ".join(p for p in [currency, amount, f"/ {unit.lower()}" if unit else ""] if p).strip()
    return f"{currency} {value}".strip()


def _date_part(value: Any) -> str:
    return str(value)[:10] if value else ""


def _job_id_from_url(url: str) -> str:
    m = re.search(r"/jobs/job/(\d+)", url)
    return m.group(1) if m else ""


def is_expired(valid_through: str, today: date | None = None) -> bool:
    """True if a JobPosting validThrough date is before today."""
    if not valid_through:
        return False
    try:
        end = datetime.fromisoformat(valid_through[:10]).date()
    except ValueError:
        return False
    return end < (today or date.today())


def parse_job_posting(html: str, page_url: str) -> RawListing | None:
    """Build a RawListing from a detail page's JobPosting JSON-LD, or None if absent."""
    posting = _find_job_posting(html)
    if posting is None or not posting.get("title"):
        return None
    org = posting.get("hiringOrganization") or {}
    company = org.get("name", "") if isinstance(org, dict) else str(org)
    remote = posting.get("jobLocationType") == "TELECOMMUTE"
    return RawListing(
        source_name="mustakbil",
        company_raw=company,
        title_raw=str(posting.get("title", "")),
        location_raw=_location(posting),
        url=str(posting.get("url") or page_url),
        posted_date_raw=str(posting.get("datePosted") or ""),
        description_raw=str(posting.get("description", "") or ""),
        work_mode_raw="remote" if remote else "",
        experience_raw=_experience(posting),
        salary_raw=_salary(posting),
        extra={
            "valid_through": _date_part(posting.get("validThrough")),
            "source_job_id": _job_id_from_url(str(posting.get("url") or page_url)),
            "employment_type": posting.get("employmentType", ""),
        },
    )


@register
class MustakbilAdapter(SourceAdapter):
    """Fetch software jobs from Mustakbil.com category pages + JobPosting JSON-LD."""

    def __init__(self, *, http_client: HttpClient, config: Config, **kwargs: object):
        self._http = http_client
        base_city = config.profile.locations.get("base", "Lahore").split(",")[0].strip()
        city_slug = re.sub(r"[^a-z0-9]+", "-", base_city.lower()).strip("-") or "lahore"
        self._listing_urls = [
            f"{_BASE_URL}/jobs/pakistan/{city_slug}/{_CATEGORY}",
            f"{_BASE_URL}/jobs/pakistan/{_CATEGORY}",
        ]

    @property
    def name(self) -> str:
        return "mustakbil"

    def available(self) -> bool:
        return True

    async def fetch(self) -> list[RawListing]:
        ids: list[str] = []
        failures: list[str] = []
        for url in self._listing_urls:
            try:
                html = await self._http.get(url, "mustakbil", cache_category="listings")
            except Exception as exc:
                failures.append(f"listing {url}: {describe_error(exc)}")
                continue
            found = parse_listing_ids(html)
            if not found:
                self._warn(f"0 job links on {url}; page layout may have changed")
            ids.extend(i for i in found if i not in ids)
        self._finish([], failures, attempted=len(self._listing_urls))

        listings: list[RawListing] = []
        detail_failures: list[str] = []
        expired = 0
        targets = ids[:MAX_DETAIL_PAGES]
        for job_id in targets:
            url = f"{_BASE_URL}/jobs/job/{job_id}"
            try:
                html = await self._http.get(url, "mustakbil", cache_category="company_pages")
            except Exception as exc:
                detail_failures.append(f"job {job_id}: {describe_error(exc)}")
                continue
            listing = parse_job_posting(html, url)
            if listing is None:
                self._warn(f"job {job_id}: no JobPosting data on detail page")
                continue
            if is_expired(listing.extra.get("valid_through", "")):
                expired += 1
                continue
            listings.append(listing)
        if expired:
            logger.info("Mustakbil: skipped %d expired postings", expired)
        if len(ids) > MAX_DETAIL_PAGES:
            logger.info("Mustakbil: %d jobs listed, fetched first %d", len(ids), MAX_DETAIL_PAGES)
        return self._finish(listings, detail_failures, attempted=len(targets))

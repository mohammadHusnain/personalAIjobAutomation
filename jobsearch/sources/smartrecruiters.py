"""SmartRecruiters public Posting API adapter (free, no key). Two-step: list, then detail.

NOTE (2026-12-07): https://api.smartrecruiters.com/robots.txt disallows all user agents except
LinkedInBot. The shared HttpClient enforces robots.txt, so this adapter fails loudly with a
robots error instead of fetching. It ships disabled in config/sources.yaml for that reason.
"""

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

_COMPANY_RE = re.compile(
    r"(?:(?:careers|jobs)\.smartrecruiters\.com|api\.smartrecruiters\.com/v1/companies)/([A-Za-z0-9_-]+)"
)
_LIST_URL = "https://api.smartrecruiters.com/v1/companies/{company}/postings?limit={limit}&offset={offset}"
_DETAIL_URL = "https://api.smartrecruiters.com/v1/companies/{company}/postings/{posting_id}"
PAGE_SIZE = 100
MAX_PAGES = 3
MAX_DETAIL_FETCHES = 15


def _extract_companies(config: Config) -> list[tuple[str, str]]:
    """Return (company_name, company_identifier) pairs from career page config."""
    companies: list[tuple[str, str]] = []
    for page in config.sources.company_career_pages:
        m = _COMPANY_RE.search(page.get("careers_url", "") or "")
        if m:
            companies.append((page["name"], m.group(1)))
    return companies


def _label(value: Any) -> str:
    return str(value.get("label") or "") if isinstance(value, dict) else ""


def _location(posting: dict[str, Any]) -> str:
    loc = posting.get("location") or {}
    text = str(loc.get("fullLocation") or "") or ", ".join(
        str(p) for p in (loc.get("city"), loc.get("region"), loc.get("country")) if p)
    if loc.get("remote"):
        return f"Remote, {text}" if text else "Remote"
    return text


def _priority(posting: dict[str, Any]) -> int:
    """0 = Pakistan or remote (fetch details first), 1 = everything else."""
    loc = posting.get("location") or {}
    return 0 if loc.get("remote") or str(loc.get("country", "")).lower() == "pk" else 1


def _description(detail: dict[str, Any]) -> str:
    sections = ((detail.get("jobAd") or {}).get("sections")) or {}
    parts = [
        str((sections.get(k) or {}).get("text") or "")
        for k in ("companyDescription", "jobDescription", "qualifications", "additionalInformation")
    ]
    return "\n".join(p for p in parts if p)


def to_raw_listing(company: str, posting: dict[str, Any], detail: dict[str, Any] | None) -> RawListing:
    identifier = (posting.get("company") or {}).get("identifier") or ""
    posting_id = str(posting.get("id", ""))
    source = detail or posting
    url = str(source.get("postingUrl") or "") or (
        f"https://jobs.smartrecruiters.com/{identifier}/{posting_id}" if identifier and posting_id else "")
    loc = posting.get("location") or {}
    return RawListing(
        source_name="smartrecruiters",
        company_raw=str((posting.get("company") or {}).get("name") or company),
        title_raw=str(posting.get("name", "")),
        location_raw=_location(posting),
        url=url,
        posted_date_raw=str(posting.get("releasedDate") or "")[:10],
        description_raw=_description(detail) if detail else "",
        work_mode_raw="remote" if loc.get("remote") else "",
        experience_raw=_label(posting.get("experienceLevel")),
        extra={
            "apply_url": str((detail or {}).get("applyUrl") or ""),
            "smartrecruiters_id": posting_id,
            "employment_type": _label(posting.get("typeOfEmployment")),
            "department": _label(posting.get("department")),
        },
    )


@register
class SmartRecruitersAdapter(SourceAdapter):
    """Fetch postings from SmartRecruiters companies listed in company_career_pages."""

    def __init__(self, *, http_client: HttpClient, config: Config, **kwargs: object):
        self._http = http_client
        self._companies = _extract_companies(config)

    @property
    def name(self) -> str:
        return "smartrecruiters"

    def available(self) -> bool:
        return len(self._companies) > 0

    async def _list_postings(self, slug: str) -> list[dict[str, Any]]:
        postings: list[dict[str, Any]] = []
        for page in range(MAX_PAGES):
            body = await self._http.get(
                _LIST_URL.format(company=slug, limit=PAGE_SIZE, offset=page * PAGE_SIZE),
                "smartrecruiters", cache_category="listings",
            )
            data = json.loads(body)
            content = data.get("content") if isinstance(data, dict) else None
            if not isinstance(content, list):
                raise ValueError("response has no 'content' list")
            postings.extend(p for p in content if isinstance(p, dict))
            total = data.get("totalFound", len(postings))
            if len(postings) >= total or not content:
                break
        else:
            self._warn(f"{slug}: stopped after {MAX_PAGES} pages ({len(postings)} postings)")
        return postings

    async def fetch(self) -> list[RawListing]:
        per_company: list[tuple[str, str, list[dict[str, Any]]]] = []
        failures: list[str] = []
        for company, slug in self._companies:
            try:
                per_company.append((company, slug, await self._list_postings(slug)))
            except Exception as exc:
                failures.append(f"{slug} ({company}): {describe_error(exc)}")
                logger.warning("SmartRecruiters '%s' (%s) failed", slug, company, exc_info=True)
        self._finish([], failures, attempted=len(self._companies))

        queue = sorted(
            ((company, slug, p) for company, slug, ps in per_company for p in ps),
            key=lambda item: _priority(item[2]),
        )
        listings: list[RawListing] = []
        detail_failures: list[str] = []
        detailed = 0
        for company, slug, posting in queue:
            detail = None
            if detailed < MAX_DETAIL_FETCHES:
                detailed += 1
                try:
                    body = await self._http.get(
                        _DETAIL_URL.format(company=slug, posting_id=posting.get("id", "")),
                        "smartrecruiters", cache_category="company_pages",
                    )
                    detail = json.loads(body)
                    if not isinstance(detail, dict):
                        raise ValueError("detail response is not an object")
                except Exception as exc:
                    detail_failures.append(f"{slug} posting {posting.get('id')}: {describe_error(exc)}")
                    continue
            listings.append(to_raw_listing(company, posting, detail))
        if len(queue) > MAX_DETAIL_FETCHES:
            self._warn(f"{len(queue) - MAX_DETAIL_FETCHES} postings kept without description "
                       f"(detail budget {MAX_DETAIL_FETCHES} per run)")
        return self._finish(listings, detail_failures, attempted=min(len(queue), MAX_DETAIL_FETCHES))

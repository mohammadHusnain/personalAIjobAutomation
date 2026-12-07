"""Tests for the Mustakbil adapter using real page captures (2026-12-05)."""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from jobsearch.sources.base import SourceUnavailableError
from jobsearch.sources.mustakbil import (
    MAX_DETAIL_PAGES,
    MustakbilAdapter,
    is_expired,
    parse_job_posting,
    parse_listing_ids,
)
from jobsearch.sources.transform import raw_to_job

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
LISTING = (FIXTURES / "mustakbil_listing.html").read_text(encoding="utf-8")
DETAIL = (FIXTURES / "mustakbil_detail.html").read_text(encoding="utf-8")


def _config(base="Lahore, Pakistan"):
    cfg = MagicMock()
    cfg.profile.locations = {"base": base}
    return cfg


def _posting_html(**overrides) -> str:
    posting = {
        "@context": "https://schema.org/", "@type": "JobPosting",
        "title": "Junior React Developer", "datePosted": "2026-12-01T10:00:00+00:00",
        "validThrough": "2027-01-31T00:00:00Z",
        "hiringOrganization": {"@type": "Organization", "name": "Acme Soft"},
        "jobLocation": {"@type": "Place", "address": {"@type": "PostalAddress",
                        "addressLocality": "Lahore", "addressCountry": "Pakistan"}},
        "experienceRequirements": {"@type": "OccupationalExperienceRequirements",
                                   "monthsOfExperience": 12},
        "description": "<p>Build React apps.</p>",
        "url": "https://www.mustakbil.com/jobs/job/1",
    }
    posting.update(overrides)
    return f'<script type="application/ld+json">{json.dumps(posting)}</script>'


class TestParsers:
    def test_listing_ids_unique_in_order(self):
        ids = parse_listing_ids(LISTING)
        assert len(ids) >= 5
        assert len(ids) == len(set(ids))
        assert all(i.isdigit() for i in ids)

    def test_listing_ids_empty_page(self):
        assert parse_listing_ids("<html></html>") == []

    def test_real_detail_page(self):
        raw = parse_job_posting(DETAIL, "https://www.mustakbil.com/jobs/job/1439068")
        assert raw is not None
        assert raw.title_raw == "AI/ML Engineer"
        assert raw.company_raw == "Talentral"
        assert raw.location_raw == "Remote, Pakistan"
        assert raw.work_mode_raw == "remote"
        assert raw.experience_raw == "60 months"
        assert raw.salary_raw.startswith("USD 3000-8000")
        assert raw.posted_date_raw == "2026-12-04T14:37:23+00:00"  # full datePosted kept (v2)
        assert raw.extra["valid_through"] == "2027-03-05"

    def test_real_detail_normalizes_and_blocks_on_experience(self):
        from jobsearch.scoring import check_hard_blockers
        job = raw_to_job(parse_job_posting(DETAIL, "https://www.mustakbil.com/jobs/job/1439068"))
        cfg = MagicMock()
        cfg.settings.filters = {"experience_months_max": 24}
        assert job.location == "Pakistan"
        assert any("experience" in b for b in check_hard_blockers(job, cfg))

    def test_onsite_location(self):
        raw = parse_job_posting(_posting_html(), "u")
        assert raw.location_raw == "Lahore, Pakistan"
        assert raw.work_mode_raw == ""
        assert raw.experience_raw == "12 months"

    def test_no_json_ld_returns_none(self):
        assert parse_job_posting("<html><h1>Job</h1></html>", "u") is None

    def test_malformed_json_ld_returns_none(self):
        assert parse_job_posting('<script type="application/ld+json">{bad</script>', "u") is None

    def test_missing_optional_fields(self):
        html = _posting_html(experienceRequirements=None, baseSalary=None, jobLocation=None,
                             description=None)
        raw = parse_job_posting(html, "u")
        assert raw.experience_raw == ""
        assert raw.salary_raw == ""
        assert raw.description_raw == ""

    @pytest.mark.parametrize("value,expected", [
        ("2026-12-04", True), ("2026-12-05", False), ("2027-01-01", False), ("", False), ("junk", False),
    ])
    def test_is_expired(self, value, expected):
        assert is_expired(value, today=date(2026, 12, 5)) is expected


class TestAdapterFetch:
    def _adapter(self, responder):
        http = MagicMock()
        http.get = AsyncMock(side_effect=responder)
        return MustakbilAdapter(http_client=http, config=_config()), http

    def test_fetches_listing_then_details(self):
        async def responder(url, *a, **kw):
            return LISTING if "/jobs/pakistan/" in url else DETAIL
        adapter, http = self._adapter(responder)
        listings = asyncio.run(adapter.fetch())
        ids = parse_listing_ids(LISTING)
        assert len(listings) == min(len(ids), MAX_DETAIL_PAGES)
        urls = [c.args[0] for c in http.get.call_args_list]
        assert urls[0] == "https://www.mustakbil.com/jobs/pakistan/lahore/computer-software"
        assert "/jobs/search" not in " ".join(urls)

    def test_expired_postings_skipped(self):
        async def responder(url, *a, **kw):
            return LISTING if "/jobs/pakistan/" in url else _posting_html(validThrough="2020-01-01")
        adapter, _ = self._adapter(responder)
        assert asyncio.run(adapter.fetch()) == []

    def test_all_listing_pages_failing_raises(self):
        async def responder(url, *a, **kw):
            raise ConnectionError("network down")
        adapter, _ = self._adapter(responder)
        with pytest.raises(SourceUnavailableError, match="network down"):
            asyncio.run(adapter.fetch())

    def test_partial_detail_failure_is_warning(self):
        calls = {"n": 0}

        async def responder(url, *a, **kw):
            if "/jobs/pakistan/" in url:
                return LISTING
            calls["n"] += 1
            if calls["n"] == 1:
                raise TimeoutError("slow")
            return DETAIL
        adapter, _ = self._adapter(responder)
        listings = asyncio.run(adapter.fetch())
        assert len(listings) >= 1
        assert any("slow" in w for w in adapter.take_warnings())

    def test_layout_change_warns(self):
        async def responder(url, *a, **kw):
            return "<html>redesigned</html>"
        adapter, _ = self._adapter(responder)
        assert asyncio.run(adapter.fetch()) == []
        assert any("layout" in w for w in adapter.take_warnings())

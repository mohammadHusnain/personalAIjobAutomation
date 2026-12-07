"""Tests for the Recruitee adapter. Fixture = real API capture (2026-12-07), see its _captured key."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from jobsearch.sources.base import SourceUnavailableError
from jobsearch.sources.recruitee import RecruiteeAdapter, _extract_companies, to_raw_listing
from jobsearch.sources.transform import raw_to_job

FIXTURE = (Path(__file__).resolve().parent.parent / "fixtures" / "recruitee_response.json").read_text(encoding="utf-8")
OFFERS = json.loads(FIXTURE)["offers"]
HOSTAWAY = {"name": "Hostaway", "careers_url": "https://hostaway.recruitee.com"}


def _config(pages):
    cfg = MagicMock()
    cfg.sources.company_career_pages = pages
    return cfg


def _adapter(side_effect, pages=(HOSTAWAY,)):
    http = MagicMock()
    http.get = AsyncMock(side_effect=side_effect)
    return RecruiteeAdapter(http_client=http, config=_config(list(pages))), http


class TestExtract:
    def test_subdomain(self):
        assert _extract_companies(_config([HOSTAWAY])) == [("Hostaway", "hostaway")]

    def test_ignores_non_company_hosts(self):
        cfg = _config([{"name": "R", "careers_url": "https://careers.recruitee.com/x"},
                       {"name": "W", "careers_url": "https://www.recruitee.com"},
                       {"name": "L", "careers_url": "https://jobs.lever.co/l"}])
        assert _extract_companies(cfg) == []


class TestParser:
    def test_real_capture_maps_fields(self):
        o = OFFERS[0]
        raw = to_raw_listing("Hostaway", o)
        assert raw.source_name == "recruitee"
        assert raw.title_raw == o["title"]
        assert raw.url == o["careers_url"]
        assert raw.extra["apply_url"] == o["careers_apply_url"]
        assert raw.posted_date_raw == o["published_at"]  # full timestamp kept (v2)
        assert raw.experience_raw == o["experience_code"].replace("_", " ")

    def test_remote_location(self):
        o = next(x for x in OFFERS if x.get("remote"))
        raw = to_raw_listing("Hostaway", o)
        assert raw.work_mode_raw == "remote"
        assert raw.location_raw.startswith("Remote")

    def test_empty_salary_is_blank(self):
        assert to_raw_listing("Hostaway", OFFERS[0]).salary_raw == ""

    def test_salary_formatting(self):
        o = {**OFFERS[0], "salary": {"min": 3000, "max": 4500, "currency": "EUR", "period": "month"}}
        assert to_raw_listing("Hostaway", o).salary_raw == "EUR 3000-4500 / month"

    def test_normalizes_to_job(self):
        job = raw_to_job(to_raw_listing("Hostaway", OFFERS[0]))
        assert job.posted_date == OFFERS[0]["published_at"][:10]
        assert job.application_url == OFFERS[0]["careers_apply_url"]


class TestFetch:
    def test_fetch_real_capture(self):
        adapter, http = _adapter([FIXTURE])
        assert len(asyncio.run(adapter.fetch())) == len(OFFERS)
        assert http.get.call_args.args[0] == "https://hostaway.recruitee.com/api/offers/"

    def test_unpublished_offers_skipped(self):
        data = json.loads(FIXTURE)
        data["offers"][0]["status"] = "closed"
        adapter, _ = _adapter([json.dumps(data)])
        assert len(asyncio.run(adapter.fetch())) == len(OFFERS) - 1

    @pytest.mark.parametrize("body", ["", "{}", '{"offers": null}', "<html>"])
    def test_bad_responses_fail_loudly(self, body):
        adapter, _ = _adapter([body])
        with pytest.raises(SourceUnavailableError):
            asyncio.run(adapter.fetch())

"""Tests for the Ashby adapter. Fixture = real API capture (2026-12-07), see its _captured key."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from jobsearch.sources.ashby import AshbyAdapter, _extract_boards, to_raw_listing
from jobsearch.sources.base import SourceUnavailableError
from jobsearch.sources.transform import raw_to_job

FIXTURE = (Path(__file__).resolve().parent.parent / "fixtures" / "ashby_response.json").read_text(encoding="utf-8")
JOBS = json.loads(FIXTURE)["jobs"]


def _config(pages):
    cfg = MagicMock()
    cfg.sources.company_career_pages = pages
    return cfg


SUPABASE = {"name": "Supabase", "careers_url": "https://jobs.ashbyhq.com/supabase"}


def _adapter(side_effect, pages=(SUPABASE,)):
    http = MagicMock()
    http.get = AsyncMock(side_effect=side_effect)
    return AshbyAdapter(http_client=http, config=_config(list(pages))), http


class TestExtractBoards:
    def test_board_url(self):
        assert _extract_boards(_config([SUPABASE])) == [("Supabase", "supabase")]

    def test_api_url_and_dotted_slug(self):
        cfg = _config([{"name": "X", "careers_url": "https://api.ashbyhq.com/posting-api/job-board/x.co"}])
        assert _extract_boards(cfg) == [("X", "x.co")]

    def test_ignores_other_ats(self):
        cfg = _config([{"name": "A", "careers_url": "https://jobs.lever.co/a"}, {"name": "B", "careers_url": ""}])
        assert _extract_boards(cfg) == []


class TestParser:
    def test_real_capture_maps_fields(self):
        raw = to_raw_listing("Supabase", JOBS[0])
        assert raw.source_name == "ashby"
        assert raw.title_raw == JOBS[0]["title"]
        assert raw.url.startswith("https://jobs.ashbyhq.com/supabase/")
        assert raw.extra["apply_url"].endswith("/application")
        assert raw.work_mode_raw == "remote"
        assert raw.location_raw.startswith("Remote")

    def test_compensation_captured(self):
        ramp = next(j for j in JOBS if (j.get("compensation") or {}).get("compensationTierSummary"))
        raw = to_raw_listing("Ramp", ramp)
        assert raw.salary_raw == ramp["compensation"]["compensationTierSummary"]
        assert "$" in raw.salary_raw

    def test_missing_compensation_is_empty(self):
        no_comp = next(j for j in JOBS if not (j.get("compensation") or {}).get("compensationTierSummary"))
        assert to_raw_listing("Supabase", no_comp).salary_raw == ""

    def test_normalizes_to_job(self):
        job = raw_to_job(to_raw_listing("Supabase", JOBS[0]))
        assert job.posted_date == JOBS[0]["publishedAt"][:10]
        assert job.application_url.endswith("/application")
        assert "<" not in job.description_summary


class TestFetch:
    def test_available_only_with_boards(self):
        assert AshbyAdapter(http_client=MagicMock(), config=_config([])).available() is False

    def test_fetch_real_capture(self):
        adapter, http = _adapter([FIXTURE])
        listings = asyncio.run(adapter.fetch())
        assert len(listings) == sum(1 for j in JOBS if j.get("isListed", True))
        assert "includeCompensation=true" in http.get.call_args.args[0]

    def test_unlisted_jobs_skipped(self):
        data = json.loads(FIXTURE)
        data["jobs"][0]["isListed"] = False
        adapter, _ = _adapter([json.dumps(data)])
        assert len(asyncio.run(adapter.fetch())) == len(JOBS) - 1

    @pytest.mark.parametrize("body", ["", "{}", '{"jobs": "nope"}', "[]"])
    def test_bad_responses_fail_loudly(self, body):
        adapter, _ = _adapter([body])
        with pytest.raises(SourceUnavailableError):
            asyncio.run(adapter.fetch())

    def test_http_error_fails_loudly(self):
        adapter, _ = _adapter(Exception("HTTP 404"))
        with pytest.raises(SourceUnavailableError, match="404"):
            asyncio.run(adapter.fetch())

    def test_one_bad_board_does_not_block_other(self):
        bad = {"name": "Gone", "careers_url": "https://jobs.ashbyhq.com/gone"}
        adapter, _ = _adapter([Exception("HTTP 404"), FIXTURE], pages=(bad, SUPABASE))
        assert asyncio.run(adapter.fetch())
        assert any("gone" in w for w in adapter.take_warnings())

"""Tests for the Remotive adapter. Fixture = real API capture (2026-12-07), see its _captured key."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from jobsearch.sources.base import SourceUnavailableError
from jobsearch.sources.remotive import RemotiveAdapter, matches, profile_keywords, to_raw_listing
from jobsearch.sources.transform import raw_to_job

FIXTURE = (Path(__file__).resolve().parent.parent / "fixtures" / "remotive_response.json").read_text(encoding="utf-8")
JOBS = json.loads(FIXTURE)["jobs"]


def _config():
    cfg = MagicMock()
    cfg.profile.positioning = ["Full-Stack Engineer", "Frontend Engineer"]
    cfg.profile.skills = {"frontend": ["React", "Next.js"], "backend": ["Node.js"]}
    return cfg


def _adapter(side_effect, **kw):
    http = MagicMock()
    http.get = AsyncMock(side_effect=side_effect)
    return RemotiveAdapter(http_client=http, config=_config(), **kw), http


class TestFilter:
    def test_keywords_from_profile(self):
        assert profile_keywords(_config()) == ["Full-Stack Engineer", "Frontend Engineer", "React", "Next.js", "Node.js"]

    def test_category_match(self):
        dev = next(j for j in JOBS if j["category"] == "Software Development")
        assert matches(dev, "software-dev", [])

    def test_other_category_without_keywords_rejected(self):
        writer = next(j for j in JOBS if j["category"] == "Writing")
        assert not matches(writer, "software-dev", ["React"])

    def test_keyword_match_outside_category(self):
        job = {"category": "All Others", "title": "Senior React Developer", "tags": []}
        assert matches(job, "software-dev", ["React"])
        assert not matches({**job, "title": "Reactive Sales Lead"}, "software-dev", ["React"])


class TestParser:
    def test_attribution_and_link_back(self):
        raw = to_raw_listing(JOBS[0])
        assert raw.source_name == "remotive"
        assert raw.url.startswith("https://remotive.com/")
        assert raw.extra["attribution"].startswith("Remotive")

    def test_location_carries_candidate_region(self):
        job = next(j for j in JOBS if j.get("candidate_required_location"))
        raw = to_raw_listing(job)
        assert raw.location_raw == f"Remote - {job['candidate_required_location']}"
        assert raw.work_mode_raw == "remote"

    def test_normalizes_to_job(self):
        job = raw_to_job(to_raw_listing(JOBS[0]))
        assert job.posted_date == JOBS[0]["publication_date"][:10]
        assert job.official_job_url == JOBS[0]["url"]


class TestFetch:
    def test_single_request_no_search_param(self):
        adapter, http = _adapter([FIXTURE])
        asyncio.run(adapter.fetch())
        assert http.get.call_count == 1
        url = http.get.call_args.args[0]
        assert "search=" not in url and "category=software-dev" in url
        assert http.get.call_args.kwargs["cache_category"] == "remotive"  # own >=6h window

    def test_fetch_filters_real_capture(self):
        adapter, _ = _adapter([FIXTURE])
        listings = asyncio.run(adapter.fetch())
        expected = [j for j in JOBS if matches(j, "software-dev", profile_keywords(_config()))]
        assert len(listings) == len(expected) and listings

    def test_nothing_matching_warns(self):
        adapter, _ = _adapter([FIXTURE], category="no-such-category", keywords=[])
        assert asyncio.run(adapter.fetch()) == []
        assert adapter.take_warnings()

    @pytest.mark.parametrize("effect", [Exception("HTTP 429"), "", '{"jobs": {}}', "not json"])
    def test_failures_are_loud(self, effect):
        adapter, _ = _adapter([effect] if isinstance(effect, str) else effect)
        with pytest.raises(SourceUnavailableError):
            asyncio.run(adapter.fetch())



def test_remotive_cache_window_is_at_least_6_hours(tmp_path):
    """Remotive terms (~4 fetches/day) hold even if settings set a shorter cache time."""
    from jobsearch.sources.http_client import ResponseCache
    cache = ResponseCache(tmp_path, {"listings": 1, "remotive": 1})
    assert cache.ttl_seconds["remotive"] == 6 * 3600
    assert ResponseCache(tmp_path / "b", {"listings": 1}).ttl_seconds["remotive"] == 6 * 3600

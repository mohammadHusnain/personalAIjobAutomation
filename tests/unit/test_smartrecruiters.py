"""Tests for the SmartRecruiters adapter.

No live capture exists: api.smartrecruiters.com/robots.txt disallows non-LinkedIn agents, so
the inline payloads below are SCHEMA EXAMPLES following the documented Posting API fields
(placeholder values, not real jobs). They only exercise the parser and the two-step flow.
"""

from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from jobsearch.sources import smartrecruiters as sr
from jobsearch.sources.base import SourceUnavailableError
from jobsearch.sources.http_client import HttpClient, RateLimiter, ResponseCache


def _posting(i: int, country: str = "us", remote: bool = False) -> dict:
    return {
        "id": f"74400000{i:04d}", "name": f"Schema Example Role {i}",
        "company": {"identifier": "ExampleCo", "name": "Example Co"},
        "releasedDate": "2026-12-01T10:00:00.000Z",
        "location": {"city": "Lahore" if country == "pk" else "Austin", "country": country, "remote": remote},
        "experienceLevel": {"id": "entry_level", "label": "Entry Level"},
        "typeOfEmployment": {"label": "Full-time"},
        "department": {"label": "Engineering"},
    }


def _detail(posting_id: str) -> dict:
    return {
        "id": posting_id,
        "postingUrl": f"https://jobs.smartrecruiters.com/ExampleCo/{posting_id}",
        "applyUrl": f"https://jobs.smartrecruiters.com/ExampleCo/{posting_id}?oga=true",
        "jobAd": {"sections": {"jobDescription": {"text": "<p>Build things.</p>"},
                               "qualifications": {"text": "<p>React.</p>"}}},
    }


def _page(postings, total):
    return json.dumps({"offset": 0, "limit": 100, "totalFound": total, "content": postings})


def _config(pages):
    cfg = MagicMock()
    cfg.sources.company_career_pages = pages
    return cfg


COMPANY = {"name": "Example Co", "careers_url": "https://careers.smartrecruiters.com/ExampleCo"}


def _routing_http(postings, fail_ids=()):
    async def get(url, *a, **kw):
        if "/postings?" in url:
            return _page(postings, len(postings))
        pid = url.rsplit("/", 1)[-1]
        if pid in fail_ids:
            raise TimeoutError("slow")
        return json.dumps(_detail(pid))
    http = MagicMock()
    http.get = AsyncMock(side_effect=get)
    return http


class TestExtract:
    def test_careers_url(self):
        assert sr._extract_companies(_config([COMPANY])) == [("Example Co", "ExampleCo")]

    def test_jobs_and_api_urls(self):
        cfg = _config([{"name": "A", "careers_url": "https://jobs.smartrecruiters.com/AcmeA"},
                       {"name": "B", "careers_url": "https://api.smartrecruiters.com/v1/companies/AcmeB/postings"}])
        assert [c for _, c in sr._extract_companies(cfg)] == ["AcmeA", "AcmeB"]


class TestTwoStepFetch:
    def test_list_then_detail(self):
        http = _routing_http([_posting(1), _posting(2)])
        adapter = sr.SmartRecruitersAdapter(http_client=http, config=_config([COMPANY]))
        listings = asyncio.run(adapter.fetch())
        assert len(listings) == 2
        assert "Build things" in listings[0].description_raw
        assert listings[0].url.startswith("https://jobs.smartrecruiters.com/ExampleCo/")
        assert listings[0].extra["apply_url"].endswith("oga=true")
        assert listings[0].experience_raw == "Entry Level"
        assert http.get.call_count == 3

    def test_pagination(self, monkeypatch):
        monkeypatch.setattr(sr, "PAGE_SIZE", 2)
        pages = {0: [_posting(1), _posting(2)], 2: [_posting(3)]}

        async def get(url, *a, **kw):
            if "/postings?" in url:
                offset = int(url.split("offset=")[1])
                return json.dumps({"totalFound": 3, "content": pages[offset]})
            return json.dumps(_detail(url.rsplit("/", 1)[-1]))
        http = MagicMock()
        http.get = AsyncMock(side_effect=get)
        listings = asyncio.run(sr.SmartRecruitersAdapter(http_client=http, config=_config([COMPANY])).fetch())
        assert len(listings) == 3

    def test_detail_budget_prioritizes_pakistan_and_remote(self, monkeypatch):
        monkeypatch.setattr(sr, "MAX_DETAIL_FETCHES", 2)
        postings = [_posting(1), _posting(2, country="pk"), _posting(3, remote=True), _posting(4)]
        adapter = sr.SmartRecruitersAdapter(http_client=_routing_http(postings), config=_config([COMPANY]))
        listings = asyncio.run(adapter.fetch())
        with_desc = {l.extra["smartrecruiters_id"] for l in listings if l.description_raw}
        assert with_desc == {postings[1]["id"], postings[2]["id"]}
        assert len(listings) == 4
        assert any("without description" in w for w in adapter.take_warnings())

    def test_failed_detail_is_skipped_and_reported(self):
        postings = [_posting(1), _posting(2)]
        adapter = sr.SmartRecruitersAdapter(http_client=_routing_http(postings, fail_ids={postings[0]["id"]}),
                                            config=_config([COMPANY]))
        listings = asyncio.run(adapter.fetch())
        assert [l.extra["smartrecruiters_id"] for l in listings] == [postings[1]["id"]]
        assert any("slow" in w for w in adapter.take_warnings())

    @pytest.mark.parametrize("body", ["", "{}", '{"content": "x"}'])
    def test_bad_list_fails_loudly(self, body):
        http = MagicMock()
        http.get = AsyncMock(return_value=body)
        with pytest.raises(SourceUnavailableError):
            asyncio.run(sr.SmartRecruitersAdapter(http_client=http, config=_config([COMPANY])).fetch())


class TestRobotsRespected:
    def test_disallowing_robots_txt_stops_the_fetch(self, tmp_path):
        """With SmartRecruiters' real robots.txt rules, the shared client refuses and the source errors."""
        from unittest.mock import patch
        import httpx
        robots = "User-agent: LinkedInBot\nAllow: /v1/companies/\n\nUser-agent: *\nDisallow: /\n"
        requested: list[str] = []

        class FakeClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

            async def get(self, url, headers=None, timeout=None):
                requested.append(url)
                return httpx.Response(200, text=robots, request=httpx.Request("GET", url))

        cache = ResponseCache(tmp_path, {"listings": 12, "company_pages": 48})
        client = HttpClient(cache, RateLimiter(min_interval=0), backoff_seconds=0)
        adapter = sr.SmartRecruitersAdapter(http_client=client, config=_config([COMPANY]))
        with patch("jobsearch.sources.http_client.httpx.AsyncClient", return_value=FakeClient()):
            with pytest.raises(SourceUnavailableError, match="RobotsDisallowedError"):
                asyncio.run(adapter.fetch())
        assert requested == ["https://api.smartrecruiters.com/robots.txt"]

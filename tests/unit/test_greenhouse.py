"""Tests for the Greenhouse adapter."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from jobsearch.sources.base import SourceUnavailableError

from jobsearch.sources.greenhouse import GreenhouseAdapter, _extract_boards

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def _make_config(career_pages: list[dict]) -> MagicMock:
    cfg = MagicMock()
    cfg.sources.company_career_pages = career_pages
    return cfg


def _make_http(response_body: str) -> MagicMock:
    http = MagicMock()
    http.get = AsyncMock(return_value=response_body)
    return http


class TestExtractBoards:
    def test_extracts_from_greenhouse_url(self):
        cfg = _make_config([
            {"name": "Arbisoft", "careers_url": "https://boards.greenhouse.io/arbisoft"},
        ])
        boards = _extract_boards(cfg)
        assert boards == [("Arbisoft", "arbisoft")]

    def test_extracts_from_ats_type(self):
        cfg = _make_config([
            {"name": "TestCo", "careers_url": "https://boards.greenhouse.io/testco", "ats_type": "greenhouse"},
        ])
        boards = _extract_boards(cfg)
        assert boards == [("TestCo", "testco")]

    def test_ignores_non_greenhouse(self):
        cfg = _make_config([
            {"name": "LeverCo", "careers_url": "https://jobs.lever.co/leverco"},
        ])
        boards = _extract_boards(cfg)
        assert boards == []

    def test_ignores_empty_url(self):
        cfg = _make_config([
            {"name": "NoCo", "careers_url": ""},
        ])
        boards = _extract_boards(cfg)
        assert boards == []


class TestGreenhouseAdapter:
    def test_name(self):
        http = _make_http("")
        cfg = _make_config([])
        adapter = GreenhouseAdapter(http_client=http, config=cfg)
        assert adapter.name == "greenhouse"

    def test_not_available_without_boards(self):
        http = _make_http("")
        cfg = _make_config([])
        adapter = GreenhouseAdapter(http_client=http, config=cfg)
        assert adapter.available() is False

    def test_available_with_boards(self):
        http = _make_http("")
        cfg = _make_config([
            {"name": "Arbisoft", "careers_url": "https://boards.greenhouse.io/arbisoft"},
        ])
        adapter = GreenhouseAdapter(http_client=http, config=cfg)
        assert adapter.available() is True

    def test_fetch_returns_raw_listings(self):
        body = (FIXTURES / "greenhouse_response.json").read_text(encoding="utf-8")
        http = _make_http(body)
        cfg = _make_config([
            {"name": "Arbisoft", "careers_url": "https://boards.greenhouse.io/arbisoft"},
        ])
        adapter = GreenhouseAdapter(http_client=http, config=cfg)
        listings = asyncio.run(adapter.fetch())
        assert len(listings) == 2

    def test_field_mapping(self):
        body = (FIXTURES / "greenhouse_response.json").read_text(encoding="utf-8")
        http = _make_http(body)
        cfg = _make_config([
            {"name": "Arbisoft", "careers_url": "https://boards.greenhouse.io/arbisoft"},
        ])
        adapter = GreenhouseAdapter(http_client=http, config=cfg)
        listings = asyncio.run(adapter.fetch())
        first = listings[0]
        assert first.source_name == "greenhouse"
        assert first.company_raw == "Arbisoft"
        assert first.title_raw == "Junior Software Engineer"
        assert first.location_raw == "Lahore, Pakistan"
        assert first.url == "https://boards.greenhouse.io/arbisoft/jobs/1001"
        assert first.extra["greenhouse_id"] == 1001
        assert "Engineering" in first.extra["departments"]

    def test_http_error_raises_unavailable(self):
        http = MagicMock()
        http.get = AsyncMock(side_effect=Exception("HTTP 404"))
        cfg = _make_config([
            {"name": "Arbisoft", "careers_url": "https://boards.greenhouse.io/arbisoft"},
        ])
        adapter = GreenhouseAdapter(http_client=http, config=cfg)
        with pytest.raises(SourceUnavailableError):
            asyncio.run(adapter.fetch())

    def test_invalid_json_raises_unavailable(self):
        http = _make_http("not json at all")
        cfg = _make_config([
            {"name": "Arbisoft", "careers_url": "https://boards.greenhouse.io/arbisoft"},
        ])
        adapter = GreenhouseAdapter(http_client=http, config=cfg)
        with pytest.raises(SourceUnavailableError):
            asyncio.run(adapter.fetch())

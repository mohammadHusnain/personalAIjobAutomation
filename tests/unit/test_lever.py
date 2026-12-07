"""Tests for the Lever adapter."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from jobsearch.sources.base import SourceUnavailableError

from jobsearch.sources.lever import LeverAdapter, _extract_slugs, _epoch_ms_to_iso

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def _make_config(career_pages: list[dict]) -> MagicMock:
    cfg = MagicMock()
    cfg.sources.company_career_pages = career_pages
    return cfg


def _make_http(response_body: str) -> MagicMock:
    http = MagicMock()
    http.get = AsyncMock(return_value=response_body)
    return http


class TestExtractSlugs:
    def test_extracts_from_lever_url(self):
        cfg = _make_config([
            {"name": "10Pearls", "careers_url": "https://jobs.lever.co/10pearls"},
        ])
        slugs = _extract_slugs(cfg)
        assert slugs == [("10Pearls", "10pearls")]

    def test_ignores_non_lever(self):
        cfg = _make_config([
            {"name": "GhCo", "careers_url": "https://boards.greenhouse.io/ghco"},
        ])
        slugs = _extract_slugs(cfg)
        assert slugs == []

    def test_ignores_empty_url(self):
        cfg = _make_config([
            {"name": "NoCo", "careers_url": ""},
        ])
        slugs = _extract_slugs(cfg)
        assert slugs == []


class TestEpochMsToIso:
    def test_converts_ms_to_date(self):
        assert _epoch_ms_to_iso(1733097600000) == "2024-12-02"

    def test_invalid_returns_empty(self):
        assert _epoch_ms_to_iso(None) == ""


class TestLeverAdapter:
    def test_name(self):
        http = _make_http("")
        cfg = _make_config([])
        adapter = LeverAdapter(http_client=http, config=cfg)
        assert adapter.name == "lever"

    def test_not_available_without_slugs(self):
        http = _make_http("")
        cfg = _make_config([])
        adapter = LeverAdapter(http_client=http, config=cfg)
        assert adapter.available() is False

    def test_available_with_slugs(self):
        http = _make_http("")
        cfg = _make_config([
            {"name": "10Pearls", "careers_url": "https://jobs.lever.co/10pearls"},
        ])
        adapter = LeverAdapter(http_client=http, config=cfg)
        assert adapter.available() is True

    def test_fetch_returns_raw_listings(self):
        body = (FIXTURES / "lever_response.json").read_text(encoding="utf-8")
        http = _make_http(body)
        cfg = _make_config([
            {"name": "10Pearls", "careers_url": "https://jobs.lever.co/10pearls"},
        ])
        adapter = LeverAdapter(http_client=http, config=cfg)
        listings = asyncio.run(adapter.fetch())
        assert len(listings) == 2

    def test_field_mapping(self):
        body = (FIXTURES / "lever_response.json").read_text(encoding="utf-8")
        http = _make_http(body)
        cfg = _make_config([
            {"name": "10Pearls", "careers_url": "https://jobs.lever.co/10pearls"},
        ])
        adapter = LeverAdapter(http_client=http, config=cfg)
        listings = asyncio.run(adapter.fetch())
        first = listings[0]
        assert first.source_name == "lever"
        assert first.company_raw == "10Pearls"
        assert first.title_raw == "Full Stack Developer"
        assert first.location_raw == "Lahore, Pakistan"
        assert first.url == "https://jobs.lever.co/10pearls/abc-123"
        # The fixture has no workplaceType; "Full-time" (commitment) is not a work mode.
        assert first.work_mode_raw == ""
        assert first.extra["lever_id"] == "abc-123"
        assert first.extra["apply_url"] == "https://jobs.lever.co/10pearls/abc-123/apply"

    @pytest.mark.parametrize("value,expected", [("remote", "remote"), ("hybrid", "hybrid"),
                                                ("onsite", "onsite"), ("unspecified", "")])
    def test_workplace_type_is_work_mode(self, value, expected):
        """Lever's workplaceType (values seen live on 2026-12-07: onsite/hybrid/remote)."""
        data = json.loads((FIXTURES / "lever_response.json").read_text(encoding="utf-8"))
        data[0]["workplaceType"] = value
        cfg = _make_config([{"name": "10Pearls", "careers_url": "https://jobs.lever.co/10pearls"}])
        listings = asyncio.run(LeverAdapter(http_client=_make_http(json.dumps(data)), config=cfg).fetch())
        assert listings[0].work_mode_raw == expected

    def test_created_at_conversion(self):
        body = (FIXTURES / "lever_response.json").read_text(encoding="utf-8")
        http = _make_http(body)
        cfg = _make_config([
            {"name": "10Pearls", "careers_url": "https://jobs.lever.co/10pearls"},
        ])
        adapter = LeverAdapter(http_client=http, config=cfg)
        listings = asyncio.run(adapter.fetch())
        assert listings[0].posted_date_raw != ""

    def test_http_error_raises_unavailable(self):
        http = MagicMock()
        http.get = AsyncMock(side_effect=Exception("HTTP 404"))
        cfg = _make_config([
            {"name": "10Pearls", "careers_url": "https://jobs.lever.co/10pearls"},
        ])
        adapter = LeverAdapter(http_client=http, config=cfg)
        with pytest.raises(SourceUnavailableError):
            asyncio.run(adapter.fetch())

    def test_invalid_json_raises_unavailable(self):
        http = _make_http("not json")
        cfg = _make_config([
            {"name": "10Pearls", "careers_url": "https://jobs.lever.co/10pearls"},
        ])
        adapter = LeverAdapter(http_client=http, config=cfg)
        with pytest.raises(SourceUnavailableError):
            asyncio.run(adapter.fetch())

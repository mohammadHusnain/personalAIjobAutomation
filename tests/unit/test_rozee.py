"""Rozee is browse-only: it must never make HTTP requests."""

from __future__ import annotations

import asyncio
import logging
from unittest.mock import AsyncMock, MagicMock

from jobsearch.sources.rozee import RozeeBrowseOnly, manual_search_urls


def test_fetch_makes_no_requests_and_logs_links(caplog):
    http = MagicMock()
    http.get = AsyncMock()
    cfg = MagicMock()
    cfg.profile.positioning = ["Frontend Engineer", "React/Next.js Developer"]
    adapter = RozeeBrowseOnly(http_client=http, config=cfg)
    with caplog.at_level(logging.INFO):
        assert asyncio.run(adapter.fetch()) == []
    http.get.assert_not_called()
    assert "rozee.pk/job/jsearch/q/Frontend%20Engineer" in caplog.text


def test_name_and_available():
    adapter = RozeeBrowseOnly()
    assert adapter.name == "rozee"
    assert adapter.available() is True


def test_manual_urls_are_encoded():
    assert manual_search_urls(["React/Next.js Developer"]) == [
        "https://www.rozee.pk/job/jsearch/q/React%2FNext.js%20Developer"
    ]

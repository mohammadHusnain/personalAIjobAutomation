"""Tests for the browse-only adapters (LinkedIn & Indeed)."""

from __future__ import annotations

import asyncio
import logging

from jobsearch.sources.browse_only import LinkedInBrowseOnly, IndeedBrowseOnly


class TestLinkedInBrowseOnly:
    def test_name(self):
        adapter = LinkedInBrowseOnly()
        assert adapter.name == "linkedin"

    def test_available(self):
        adapter = LinkedInBrowseOnly()
        assert adapter.available() is True

    def test_fetch_returns_empty(self):
        adapter = LinkedInBrowseOnly()
        result = asyncio.run(adapter.fetch())
        assert result == []

    def test_fetch_logs_instructions(self, caplog):
        adapter = LinkedInBrowseOnly()
        with caplog.at_level(logging.INFO):
            asyncio.run(adapter.fetch())
        assert "linkedin.com/jobs" in caplog.text.lower()

    def test_accepts_kwargs(self):
        adapter = LinkedInBrowseOnly(http_client="ignored", config="ignored", extra="stuff")
        assert adapter.name == "linkedin"


class TestIndeedBrowseOnly:
    def test_name(self):
        adapter = IndeedBrowseOnly()
        assert adapter.name == "indeed"

    def test_available(self):
        adapter = IndeedBrowseOnly()
        assert adapter.available() is True

    def test_fetch_returns_empty(self):
        adapter = IndeedBrowseOnly()
        result = asyncio.run(adapter.fetch())
        assert result == []

    def test_fetch_logs_instructions(self, caplog):
        adapter = IndeedBrowseOnly()
        with caplog.at_level(logging.INFO):
            asyncio.run(adapter.fetch())
        assert "indeed.com" in caplog.text.lower()

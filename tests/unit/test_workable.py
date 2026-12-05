"""Tests for the Workable adapter using a real API capture (2026-12-05)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from jobsearch.sources.base import SourceUnavailableError
from jobsearch.sources.transform import raw_to_job
from jobsearch.sources.workable import WorkableAdapter, _extract_accounts, to_raw_listing

FIXTURE = (Path(__file__).resolve().parent.parent / "fixtures" / "workable_response.json").read_text(
    encoding="utf-8")


def _config(pages):
    cfg = MagicMock()
    cfg.sources.company_career_pages = pages
    return cfg


DEVSINC = {"name": "Devsinc", "careers_url": "https://apply.workable.com/devsinc-17"}


class TestExtractAccounts:
    def test_from_careers_url(self):
        assert _extract_accounts(_config([DEVSINC])) == [("Devsinc", "devsinc-17")]

    def test_api_url_form(self):
        cfg = _config([{"name": "X", "careers_url":
                        "https://apply.workable.com/api/v1/widget/accounts/xco"}])
        assert _extract_accounts(cfg) == [("X", "xco")]

    def test_ignores_other_and_empty(self):
        cfg = _config([{"name": "A", "careers_url": ""},
                       {"name": "B", "careers_url": "https://jobs.lever.co/b"}])
        assert _extract_accounts(cfg) == []


class TestAdapter:
    def _adapter(self, side_effect, pages=(DEVSINC,)):
        http = MagicMock()
        http.get = AsyncMock(side_effect=side_effect)
        return WorkableAdapter(http_client=http, config=_config(list(pages))), http

    def test_available_only_with_accounts(self):
        assert WorkableAdapter(http_client=MagicMock(), config=_config([])).available() is False
        assert WorkableAdapter(http_client=MagicMock(), config=_config([DEVSINC])).available() is True

    def test_fetch_real_capture(self):
        adapter, http = self._adapter([FIXTURE])
        listings = asyncio.run(adapter.fetch())
        assert len(listings) == len(json.loads(FIXTURE)["jobs"])
        first = listings[0]
        assert first.source_name == "workable"
        assert first.company_raw == "Devsinc"
        assert first.url.startswith("https://apply.workable.com/j/")
        assert first.extra["apply_url"].endswith("/apply")
        assert "details=true" in http.get.call_args.args[0]

    def test_real_capture_normalizes(self):
        adapter, _ = self._adapter([FIXTURE])
        job = raw_to_job(asyncio.run(adapter.fetch())[0])
        assert job.location in {"Lahore", "Islamabad", "Karachi", "Pakistan"}
        assert job.posted_date
        assert job.application_url.endswith("/apply")

    def test_remote_job_mapping(self):
        raw = to_raw_listing("Co", {"title": "Dev", "telecommuting": True, "country": "Pakistan",
                                    "url": "https://apply.workable.com/j/X"})
        assert raw.work_mode_raw == "remote"
        assert raw.location_raw == "Remote, Pakistan"

    def test_all_accounts_failing_raises(self):
        adapter, _ = self._adapter(Exception("HTTP 404"))
        with pytest.raises(SourceUnavailableError):
            asyncio.run(adapter.fetch())

    def test_unexpected_shape_raises(self):
        adapter, _ = self._adapter(['{"error": "nope"}'])
        with pytest.raises(SourceUnavailableError, match="jobs"):
            asyncio.run(adapter.fetch())

    def test_one_bad_account_does_not_block_other(self):
        other = {"name": "Other", "careers_url": "https://apply.workable.com/other"}
        adapter, _ = self._adapter([Exception("HTTP 404"), FIXTURE], pages=(other, DEVSINC))
        listings = asyncio.run(adapter.fetch())
        assert listings and all(l.company_raw == "Devsinc" for l in listings)
        assert any("other" in w for w in adapter.take_warnings())

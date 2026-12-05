"""Tests for the discovery pipeline orchestrator."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from jobsearch.db import get_connection, migrate, count_jobs, job_exists
from jobsearch.discovery import run_discovery
from jobsearch.sources.base import RawListing


def _make_raw(
    source: str = "test_source",
    company: str = "Acme",
    title: str = "Software Engineer",
    location: str = "Lahore",
) -> RawListing:
    return RawListing(
        source_name=source,
        company_raw=company,
        title_raw=title,
        location_raw=location,
        url=f"https://example.com/{title.lower().replace(' ', '-')}",
        posted_date_raw="2026-12-01",
        description_raw="A job description.",
    )


def _make_config(tmp_path):
    cfg = MagicMock()
    cfg.cache_dir = tmp_path / "cache"
    cfg.settings.cache = {"ttl_hours": {"listings": 12, "company_pages": 48}}
    cfg.settings.rate_limit = {"min_interval_seconds": 0, "max_requests_per_run": 100}
    cfg.sources.sources = []
    cfg.sources.company_career_pages = []
    return cfg


def _make_mock_adapter(name: str, listings: list[RawListing]):
    adapter = MagicMock()
    adapter.name = name
    adapter.available.return_value = True
    adapter.fetch = AsyncMock(return_value=listings)
    return adapter


class TestRunDiscovery:
    def test_new_jobs_inserted(self, tmp_path):
        cfg = _make_config(tmp_path)
        db_path = tmp_path / "test.db"
        conn = get_connection(db_path)
        migrate(conn)

        raw1 = _make_raw(title="Frontend Dev")
        raw2 = _make_raw(title="Backend Dev")
        mock_adapter = _make_mock_adapter("test_source", [raw1, raw2])

        with patch("jobsearch.discovery._ensure_registered"), \
             patch("jobsearch.discovery.get_enabled_adapters", return_value=[mock_adapter]):
            result = asyncio.run(run_discovery(cfg, conn))

        assert result.total_fetched == 2
        assert result.total_new == 2
        assert result.total_duplicate == 0
        assert count_jobs(conn) == 2
        conn.close()

    def test_duplicates_detected(self, tmp_path):
        cfg = _make_config(tmp_path)
        db_path = tmp_path / "test.db"
        conn = get_connection(db_path)
        migrate(conn)

        raw = _make_raw(title="Same Job")
        mock_adapter = _make_mock_adapter("test_source", [raw])

        with patch("jobsearch.discovery._ensure_registered"), \
             patch("jobsearch.discovery.get_enabled_adapters", return_value=[mock_adapter]):
            result1 = asyncio.run(run_discovery(cfg, conn))
            result2 = asyncio.run(run_discovery(cfg, conn))

        assert result1.total_new == 1
        assert result2.total_new == 0
        assert result2.total_duplicate == 1
        assert count_jobs(conn) == 1
        conn.close()

    def test_dry_run_no_writes(self, tmp_path):
        cfg = _make_config(tmp_path)
        db_path = tmp_path / "test.db"
        conn = get_connection(db_path)
        migrate(conn)

        raw = _make_raw(title="Dry Run Job")
        mock_adapter = _make_mock_adapter("test_source", [raw])

        with patch("jobsearch.discovery._ensure_registered"), \
             patch("jobsearch.discovery.get_enabled_adapters", return_value=[mock_adapter]):
            result = asyncio.run(run_discovery(cfg, conn, dry_run=True))

        assert result.total_new == 1
        assert result.dry_run is True
        assert count_jobs(conn) == 0
        conn.close()

    def test_source_filter(self, tmp_path):
        cfg = _make_config(tmp_path)
        db_path = tmp_path / "test.db"
        conn = get_connection(db_path)
        migrate(conn)

        adapter_a = _make_mock_adapter("alpha", [_make_raw(source="alpha", title="Alpha Job")])
        adapter_b = _make_mock_adapter("beta", [_make_raw(source="beta", title="Beta Job")])

        with patch("jobsearch.discovery._ensure_registered"), \
             patch("jobsearch.discovery.get_enabled_adapters", return_value=[adapter_a, adapter_b]):
            result = asyncio.run(run_discovery(cfg, conn, source_filter="alpha"))

        assert result.total_fetched == 1
        assert "alpha" in result.source_counts
        assert "beta" not in result.source_counts
        conn.close()

    def test_adapter_error_captured(self, tmp_path):
        cfg = _make_config(tmp_path)
        db_path = tmp_path / "test.db"
        conn = get_connection(db_path)
        migrate(conn)

        failing_adapter = MagicMock()
        failing_adapter.name = "broken"
        failing_adapter.available.return_value = True
        failing_adapter.fetch = AsyncMock(side_effect=RuntimeError("boom"))

        ok_adapter = _make_mock_adapter("ok_source", [_make_raw(source="ok_source")])

        with patch("jobsearch.discovery._ensure_registered"), \
             patch("jobsearch.discovery.get_enabled_adapters", return_value=[failing_adapter, ok_adapter]):
            result = asyncio.run(run_discovery(cfg, conn))

        assert result.total_errors == 1
        assert len(result.errors) == 1
        assert "broken" in result.errors[0]
        assert result.total_fetched == 1
        conn.close()

    def test_source_counts_populated(self, tmp_path):
        cfg = _make_config(tmp_path)
        db_path = tmp_path / "test.db"
        conn = get_connection(db_path)
        migrate(conn)

        adapter = _make_mock_adapter("src", [_make_raw(), _make_raw(title="Dev 2")])

        with patch("jobsearch.discovery._ensure_registered"), \
             patch("jobsearch.discovery.get_enabled_adapters", return_value=[adapter]):
            result = asyncio.run(run_discovery(cfg, conn))

        assert result.source_counts["src"] == 2
        conn.close()

    def test_nonexistent_source_filter(self, tmp_path):
        cfg = _make_config(tmp_path)
        db_path = tmp_path / "test.db"
        conn = get_connection(db_path)
        migrate(conn)

        adapter = _make_mock_adapter("real", [_make_raw()])

        with patch("jobsearch.discovery._ensure_registered"), \
             patch("jobsearch.discovery.get_enabled_adapters", return_value=[adapter]):
            result = asyncio.run(run_discovery(cfg, conn, source_filter="fake"))

        assert result.total_errors == 1
        assert "fake" in result.errors[0]
        conn.close()


class TestCrossSourceMerge:
    """QA M1: duplicates from a second source keep that source's URL."""

    def _run(self, tmp_path, adapters, dry_run=False):
        cfg = _make_config(tmp_path)
        conn = get_connection(tmp_path / "test.db")
        migrate(conn)
        with patch("jobsearch.discovery._ensure_registered"), \
             patch("jobsearch.discovery.get_enabled_adapters", return_value=adapters):
            result = asyncio.run(run_discovery(cfg, conn, dry_run=dry_run))
        return conn, result

    def test_second_source_ref_merged(self, tmp_path):
        a = _make_raw(source="mustakbil", company="Systems Pvt Ltd", location="LHR")
        b = _make_raw(source="workable", company="Systems Ltd", location="Lahore")
        b.url = "https://apply.workable.com/j/ABC"
        conn, result = self._run(tmp_path, [
            _make_mock_adapter("mustakbil", [a]), _make_mock_adapter("workable", [b]),
        ])
        assert result.total_new == 1
        assert result.total_duplicate == 1
        refs = conn.execute("SELECT source, source_url FROM job_sources").fetchall()
        assert {r["source"] for r in refs} == {"mustakbil", "workable"}
        conn.close()

    def test_dry_run_dedups_within_run(self, tmp_path):
        a = _make_raw(source="s1")
        b = _make_raw(source="s2")
        conn, result = self._run(tmp_path, [
            _make_mock_adapter("s1", [a]), _make_mock_adapter("s2", [b]),
        ], dry_run=True)
        assert result.total_new == 1
        assert result.total_duplicate == 1
        assert count_jobs(conn) == 0
        conn.close()

    def test_rerun_is_idempotent(self, tmp_path):
        raws = [_make_raw(title=f"Role {i}") for i in range(5)]
        conn, first = self._run(tmp_path, [_make_mock_adapter("s", raws)])
        conn.close()
        conn, second = self._run(tmp_path, [_make_mock_adapter("s", raws)])
        assert first.total_new == 5
        assert second.total_new == 0 and second.total_duplicate == 5
        assert count_jobs(conn) == 5
        conn.close()

"""Tests for the discovery pipeline orchestrator."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from jobsearch.db import get_connection, migrate, count_jobs, job_exists
from jobsearch.discovery import run_discovery
from jobsearch.sources.base import RawListing


# Postings dated yesterday so the 30-day rule never makes these fixtures age out.
_RECENT = (date.today() - timedelta(days=1)).isoformat()


def _make_raw(
    source: str = "test_source",
    company: str = "Acme",
    title: str = "Junior React Developer",
    location: str = "Lahore",
    experience: str = "",
    work_mode: str = "",
) -> RawListing:
    # Defaults describe an eligible job (strict rules: role, Lahore/remote-PK, 0-2 years).
    return RawListing(
        source_name=source,
        company_raw=company,
        title_raw=title,
        location_raw=location,
        url=f"https://example.com/{title.lower().replace(' ', '-')}",
        posted_date_raw=_RECENT,
        description_raw="Build React features with TypeScript and write clean code.",
        experience_raw=experience,
        work_mode_raw=work_mode,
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

        raw = _make_raw(title="Junior Node.js Developer")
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

        raw = _make_raw(title="Junior Frontend Engineer")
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
        raws = [_make_raw(title=f"Junior React Developer {i}") for i in range(5)]
        conn, first = self._run(tmp_path, [_make_mock_adapter("s", raws)])
        conn.close()
        conn, second = self._run(tmp_path, [_make_mock_adapter("s", raws)])
        assert first.total_new == 5
        assert second.total_new == 0 and second.total_duplicate == 5
        assert count_jobs(conn) == 5
        conn.close()


class TestStrictFiltering:
    """Only frontend/backend/full-stack/product roles, Lahore or Pakistan-eligible remote, 0-2 years."""

    def _run(self, tmp_path, raws, dry_run=False):
        cfg = _make_config(tmp_path)
        cfg.settings.filters = {"experience_months_max": 24, "onsite_city": "Lahore"}
        conn = get_connection(tmp_path / "test.db")
        migrate(conn)
        with patch("jobsearch.discovery._ensure_registered"), \
             patch("jobsearch.discovery.get_enabled_adapters", return_value=[_make_mock_adapter("s", raws)]):
            result = asyncio.run(run_discovery(cfg, conn, dry_run=dry_run))
        return conn, result

    def test_irrelevant_jobs_not_stored(self, tmp_path):
        raws = [
            _make_raw(title="Strategic CSM (East Coast)"),
            _make_raw(title="Talent Partner"),
            _make_raw(title="Engineering Manager"),
            _make_raw(title="Junior React Developer", location="Karachi"),
            _make_raw(title="Frontend Engineer", experience="2+ years"),
            _make_raw(title="Junior React Developer"),
        ]
        conn, result = self._run(tmp_path, raws)
        assert result.total_new == 1
        assert result.filtered == {"role": 3, "location": 1, "experience": 1}
        assert result.total_filtered == 5
        rows = conn.execute("SELECT title, status, role_family, country_eligibility FROM jobs").fetchall()
        assert [tuple(r) for r in rows] == [("Junior React Developer", "New", "frontend", "lahore_onsite")]
        conn.close()

    def test_unverified_stored_but_flagged(self, tmp_path):
        raw = _make_raw(title="Junior Backend Engineer", location="Remote", work_mode="remote")
        conn, result = self._run(tmp_path, [raw])
        assert result.total_new == 1 and result.total_unverified == 1
        assert conn.execute("SELECT status FROM jobs").fetchone()[0] == "Unverified"
        conn.close()

    def test_rejected_job_never_reappears_on_rerun(self, tmp_path):
        raws = [_make_raw(title="Product Manager"), _make_raw(title="Junior React Developer")]
        conn, _ = self._run(tmp_path, raws)
        conn.close()
        conn, second = self._run(tmp_path, raws)
        assert second.total_new == 0 and second.total_duplicate == 1 and second.total_filtered == 1
        assert count_jobs(conn) == 1
        conn.close()

    def test_dry_run_lists_filtered_reasons(self, tmp_path):
        conn, result = self._run(tmp_path, [_make_raw(title="Legal Operations Specialist")], dry_run=True)
        assert result.filtered_details and "Legal Operations Specialist" in result.filtered_details[0]
        assert count_jobs(conn) == 0
        conn.close()

    def test_strict_off_keeps_old_behaviour(self, tmp_path):
        cfg = _make_config(tmp_path)
        cfg.settings.filters = {"strict_eligibility": False}
        conn = get_connection(tmp_path / "test.db")
        migrate(conn)
        adapter = _make_mock_adapter("s", [_make_raw(title="Talent Partner")])
        with patch("jobsearch.discovery._ensure_registered"), \
             patch("jobsearch.discovery.get_enabled_adapters", return_value=[adapter]):
            result = asyncio.run(run_discovery(cfg, conn))
        assert result.total_new == 1 and not result.filtered
        conn.close()


class TestRecheck:
    """Existing records are re-evaluated; later workflow stages and history are untouched."""

    def _seed(self, conn, title, status="New", location="Lahore"):
        from jobsearch.models import Job
        from jobsearch.db import insert_job
        job = Job(job_id=f"id{abs(hash((title, status))) % 10**8}", dedup_key=f"k|{title}|{status}",
                  company="Acme", title=title, location=location, status=status, posted_date=_RECENT,
                  description_summary="Build React features with TypeScript and write clean code.")
        insert_job(conn, job)
        return job.job_id

    def _cfg(self, tmp_path):
        cfg = _make_config(tmp_path)
        cfg.settings.filters = {"experience_months_max": 24, "onsite_city": "Lahore"}
        return cfg

    def test_recheck_reclassifies_and_logs(self, tmp_path):
        from jobsearch.db import get_job, get_status_log
        from jobsearch.discovery import recheck_jobs
        conn = get_connection(tmp_path / "t.db")
        migrate(conn)
        bad = self._seed(conn, "Strategic Customer Success Manager")
        good = self._seed(conn, "Junior React Developer")
        unsure = self._seed(conn, "Junior React Developer (Remote)", location="Remote")
        result = recheck_jobs(self._cfg(tmp_path), conn)
        assert (result.checked, result.to_ineligible, result.to_unverified, result.unchanged) == (3, 1, 1, 1)
        assert get_job(conn, bad).status == "Ineligible"
        assert get_status_log(conn, bad)[-1].note.startswith("eligibility:")
        assert get_job(conn, good).role_family == "frontend"
        assert get_job(conn, unsure).status == "Unverified"
        assert count_jobs(conn) == 3  # nothing deleted
        conn.close()

    def test_recheck_never_touches_later_stages(self, tmp_path):
        from jobsearch.db import get_job
        from jobsearch.discovery import recheck_jobs
        conn = get_connection(tmp_path / "t.db")
        migrate(conn)
        ids = {s: self._seed(conn, "Engineering Manager", status=s)
               for s in ("Shortlisted", "Preparing", "Approved", "Applied", "Interview")}
        result = recheck_jobs(self._cfg(tmp_path), conn)
        assert result.checked == 0
        assert all(get_job(conn, i).status == s for s, i in ids.items())
        conn.close()

    def test_unverified_job_promoted_when_rules_pass(self, tmp_path):
        from jobsearch.db import get_job
        from jobsearch.discovery import recheck_jobs
        conn = get_connection(tmp_path / "t.db")
        migrate(conn)
        jid = self._seed(conn, "Junior React Developer", status="Unverified")
        result = recheck_jobs(self._cfg(tmp_path), conn)
        assert result.to_new == 1 and get_job(conn, jid).status == "New"
        conn.close()

    def test_dry_run_changes_nothing(self, tmp_path):
        from jobsearch.db import get_job
        from jobsearch.discovery import recheck_jobs
        conn = get_connection(tmp_path / "t.db")
        migrate(conn)
        jid = self._seed(conn, "Talent Partner")
        result = recheck_jobs(self._cfg(tmp_path), conn, dry_run=True)
        assert result.to_ineligible == 1 and get_job(conn, jid).status == "New"
        conn.close()

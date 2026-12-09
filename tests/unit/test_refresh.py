"""Refresh foundation: lease lock, run records, per-source status, updates with history,
dedup by id/url/key, schedule maths. Controllable clock and mocked sources; no network."""

from __future__ import annotations

import asyncio
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from jobsearch.config import load_config
from jobsearch.db import (
    acquire_refresh_run, count_jobs, get_connection, get_job, get_status_log, list_job_changes,
    list_refresh_runs, list_source_refresh_status, migrate,
)
from jobsearch.discovery import run_discovery
from jobsearch.refresh import FAILED, PARTIAL, SUCCESS, BUSY, next_run_after, refresh_status, run_refresh
from jobsearch.sources.base import RawListing

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)          # 15:00 Asia/Karachi
DESC = "Build React features with TypeScript and Node.js APIs; write clean code."


def raw(title="Junior React Developer", job_id="101", location="Lahore", posted="2026-12-07T08:00:00Z",
        source="ashby", company="Acme", url=None, experience="", description=DESC):
    return RawListing(
        source_name=source, company_raw=company, title_raw=title, location_raw=location,
        url=url or f"https://jobs.example.com/acme/{job_id}?utm_source=x", posted_date_raw=posted,
        description_raw=description, experience_raw=experience,
        extra={"source_job_id": job_id},
    )


def adapter(name, listings=None, error=None):
    a = MagicMock()
    a.name = name
    a.fetch = AsyncMock(side_effect=error) if error else AsyncMock(return_value=listings or [])
    a.take_warnings.return_value = []
    return a


@pytest.fixture
def cfg(tmp_project: Path):
    c = load_config(tmp_project)
    c.settings.rate_limit["min_interval_seconds"] = 0
    return c


def discover(cfg, conn, adapters, now=NOW, **kw):
    with patch("jobsearch.discovery._ensure_registered"), \
         patch("jobsearch.discovery.get_enabled_adapters", return_value=adapters):
        return asyncio.run(run_discovery(cfg, conn, now=now, **kw))


def refresh(cfg, adapters, now=NOW, trigger="manual"):
    with patch("jobsearch.discovery._ensure_registered"), \
         patch("jobsearch.discovery.get_enabled_adapters", return_value=adapters):
        return run_refresh(cfg, trigger, now_fn=lambda: now)


@pytest.fixture
def conn(cfg):
    c = get_connection(cfg.db_path)
    migrate(c)
    yield c
    c.close()


# ----------------------------------------------------------------------------- inserts & updates

class TestInsertAndUpdate:
    def test_new_job_has_ids_timestamps_and_eligibility(self, cfg, conn):
        result = discover(cfg, conn, [adapter("ashby", [raw()])])
        assert result.total_new == 1
        job = get_job(conn, result.new_jobs[0].job_id)
        assert job.source_job_id == "101"
        assert job.canonical_url == "https://jobs.example.com/acme/101"   # tracking param removed
        assert job.posted_at == "2026-12-07T08:00:00+00:00" and job.posted_precision == "datetime"
        assert job.discovered_at == job.last_verified_at == NOW.isoformat()
        assert job.role_family == "frontend" and job.country_eligibility == "lahore_onsite"
        assert job.pre_score is not None and job.eligibility_reason

    def test_rerun_is_not_new_again_and_verifies(self, cfg, conn):
        discover(cfg, conn, [adapter("ashby", [raw()])])
        later = NOW + timedelta(hours=2)
        second = discover(cfg, conn, [adapter("ashby", [raw()])], now=later)
        assert second.total_new == 0 and second.total_unchanged == 1 and second.total_updated == 0
        job = conn.execute("SELECT discovered_at, last_verified_at FROM jobs").fetchone()
        assert job["discovered_at"] == NOW.isoformat()            # first-seen never moves
        assert job["last_verified_at"] == later.isoformat()

    def test_change_at_source_updates_with_history(self, cfg, conn):
        first = discover(cfg, conn, [adapter("ashby", [raw()])])
        jid = first.new_jobs[0].job_id
        changed = raw(title="Junior React Developer (Next.js)")
        result = discover(cfg, conn, [adapter("ashby", [changed])], now=NOW + timedelta(hours=2))
        assert result.total_updated == 1 and result.total_new == 0
        assert get_job(conn, jid).title == "Junior React Developer (Next.js)"
        history = list_job_changes(conn, jid)
        assert [(h["field"], h["old_value"]) for h in history] == [("title", "Junior React Developer")]

    def test_update_that_breaks_rules_moves_new_job_to_ineligible(self, cfg, conn):
        jid = discover(cfg, conn, [adapter("ashby", [raw()])]).new_jobs[0].job_id
        discover(cfg, conn, [adapter("ashby", [raw(experience="3-5 years")])], now=NOW + timedelta(hours=2))
        assert get_job(conn, jid).status == "Ineligible"
        assert "after source update" in get_status_log(conn, jid)[-1].note

    def test_update_never_touches_application_stage(self, cfg, conn):
        from jobsearch.tracker import transition_job
        jid = discover(cfg, conn, [adapter("ashby", [raw()])]).new_jobs[0].job_id
        transition_job(conn, jid, "Shortlisted")
        discover(cfg, conn, [adapter("ashby", [raw(experience="3-5 years")])], now=NOW + timedelta(hours=2))
        assert get_job(conn, jid).status == "Shortlisted"

    def test_empty_field_from_source_does_not_wipe_data(self, cfg, conn):
        jid = discover(cfg, conn, [adapter("ashby", [raw()])]).new_jobs[0].job_id
        discover(cfg, conn, [adapter("ashby", [raw(description="")])], now=NOW + timedelta(hours=2))
        assert get_job(conn, jid).description_summary


class TestDedup:
    def test_same_source_id_with_new_url_is_same_job(self, cfg, conn):
        discover(cfg, conn, [adapter("ashby", [raw(url="https://a.example/1")])])
        r = discover(cfg, conn, [adapter("ashby", [raw(url="https://a.example/1-renamed")])])
        assert r.total_new == 0 and count_jobs(conn) == 1

    def test_same_canonical_url_is_same_job(self, cfg, conn):
        discover(cfg, conn, [adapter("ashby", [raw(job_id="", url="https://a.example/job/1/")])])
        r = discover(cfg, conn, [adapter("ashby", [raw(job_id="", url="https://A.example/job/1?ref=x")])])
        assert r.total_new == 0 and count_jobs(conn) == 1

    def test_cross_source_exact_match_merged_with_both_links(self, cfg, conn):
        discover(cfg, conn, [adapter("ashby", [raw()]),
                             adapter("lever", [raw(source="lever", job_id="zz", url="https://l.example/zz")])])
        assert count_jobs(conn) == 1
        assert {r[0] for r in conn.execute("SELECT source FROM job_sources")} == {"ashby", "lever"}

    def test_similar_titles_at_other_companies_stay_separate(self, cfg, conn):
        discover(cfg, conn, [adapter("ashby", [raw(), raw(company="Beta", job_id="102")])])
        assert count_jobs(conn) == 2

    def test_unique_index_blocks_duplicate_source_id(self, conn):
        conn.execute("INSERT INTO jobs (job_id, dedup_key, company, title, source, source_job_id) "
                     "VALUES ('a', 'k1', 'c', 't', 'ashby', 'X')")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO jobs (job_id, dedup_key, company, title, source, source_job_id) "
                         "VALUES ('b', 'k2', 'c', 't', 'ashby', 'X')")


class TestDateRules:
    def test_older_than_30_days_never_stored(self, cfg, conn):
        r = discover(cfg, conn, [adapter("ashby", [raw(posted="2026-11-01T00:00:00Z")])])
        assert r.total_new == 0 and r.filtered == {"date": 1}

    def test_unknown_posting_date_is_unverified(self, cfg, conn):
        r = discover(cfg, conn, [adapter("ashby", [raw(posted="")])])
        assert r.total_new == 1 and r.total_unverified == 1
        assert conn.execute("SELECT status, posted_precision FROM jobs").fetchone()[:] == ("Unverified", "unknown")


# ----------------------------------------------------------------------------- refresh runs

class TestRefreshRuns:
    def test_success_records_run_and_sources(self, cfg):
        out = refresh(cfg, [adapter("ashby", [raw()]), adapter("lever", [])])
        assert out.status == SUCCESS and out.summary["new"] == 1
        conn = get_connection(cfg.db_path)
        runs = list_refresh_runs(conn)
        srcs = list_source_refresh_status(conn)
        conn.close()
        assert runs[0]["status"] == SUCCESS and runs[0]["trigger"] == "manual"
        assert srcs["ashby"]["last_success_at"] == NOW.isoformat() and not srcs["ashby"]["last_error"]

    def test_one_failed_source_is_partial_and_others_still_saved(self, cfg):
        out = refresh(cfg, [adapter("ashby", [raw()]), adapter("lever", error=RuntimeError("HTTP 503"))])
        assert out.status == PARTIAL and out.summary["new"] == 1
        assert out.summary["failed_sources"] == ["lever"]
        conn = get_connection(cfg.db_path)
        srcs = list_source_refresh_status(conn)
        conn.close()
        assert "503" in srcs["lever"]["last_error"] and srcs["ashby"]["last_success_at"]

    def test_all_sources_failed_is_failed(self, cfg):
        out = refresh(cfg, [adapter("ashby", error=RuntimeError("down"))])
        assert out.status == FAILED

    def test_running_refresh_blocks_a_second_one(self, cfg):
        conn = get_connection(cfg.db_path)
        migrate(conn)
        assert acquire_refresh_run(conn, "scheduled", NOW) is not None   # e.g. the scheduled task
        conn.close()
        # Within the 3-minute lease a run counts as alive (a live run beats every 30 s).
        out = refresh(cfg, [adapter("ashby", [raw()])], now=NOW + timedelta(minutes=2))
        assert out.status == BUSY

    def test_crashed_run_is_marked_interrupted_and_next_run_proceeds(self, cfg):
        conn = get_connection(cfg.db_path)
        migrate(conn)
        acquire_refresh_run(conn, "scheduled", NOW)          # process died: no heartbeat, never finished
        conn.close()
        out = refresh(cfg, [adapter("ashby", [raw()])], now=NOW + timedelta(minutes=45))
        assert out.status == SUCCESS
        conn = get_connection(cfg.db_path)
        statuses = [r["status"] for r in list_refresh_runs(conn)]
        conn.close()
        assert statuses == [SUCCESS, "interrupted"]

    def test_concurrent_callers_only_one_runs(self, cfg):
        gate = threading.Event()
        results: list[str] = []

        async def slow(config, conn, **kw):
            gate.wait(5)
            from jobsearch.discovery import DiscoveryResult
            return DiscoveryResult()

        def go():
            results.append(run_refresh(cfg, "manual", discovery=slow).status)

        first = threading.Thread(target=go)
        first.start()
        deadline = datetime.now().timestamp() + 3
        while datetime.now().timestamp() < deadline and refresh_status(cfg)["running"] is None:
            threading.Event().wait(0.02)
        results.append(run_refresh(cfg, "scheduled", discovery=slow).status)
        gate.set()
        first.join(5)
        assert sorted(results) == [BUSY, SUCCESS]

    def test_unexpected_crash_is_recorded_not_left_running(self, cfg):
        async def boom(*a, **kw):
            raise RuntimeError("disk full")
        out = run_refresh(cfg, "scheduled", discovery=boom)
        assert out.status == FAILED and "disk full" in out.error
        assert refresh_status(cfg)["running"] is None


class TestSchedule:
    @pytest.mark.parametrize("now,expected_local", [
        (datetime(2026, 12, 7, 9, 59, tzinfo=timezone.utc), "16:00"),   # 14:59 PKT
        (datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc), "16:00"),   # exactly 15:00 PKT
        (datetime(2026, 12, 7, 18, 59, tzinfo=timezone.utc), "00:00"),  # 23:59 PKT -> next midnight
        (datetime(2026, 12, 7, 19, 0, tzinfo=timezone.utc), "02:00"),   # 00:00 PKT -> 02:00
    ])
    def test_next_run_on_even_hours_in_configured_tz(self, cfg, now, expected_local):
        from zoneinfo import ZoneInfo
        nxt = next_run_after(cfg, now).astimezone(ZoneInfo("Asia/Karachi"))
        assert nxt.strftime("%H:%M") == expected_local and nxt > now

    def test_other_timezone_from_config(self, cfg):
        cfg.settings.refresh["timezone"] = "UTC"
        nxt = next_run_after(cfg, datetime(2026, 12, 7, 9, 30, tzinfo=timezone.utc))
        assert nxt == datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)

    def test_interval_must_divide_a_day(self, cfg):
        cfg.settings.refresh["interval_hours"] = 5
        with pytest.raises(ValueError):
            next_run_after(cfg, NOW)

    def test_status_is_stale_when_no_recent_success(self, cfg):
        assert refresh_status(cfg, NOW)["stale"] is True
        refresh(cfg, [adapter("ashby", [raw()])])
        assert refresh_status(cfg, NOW + timedelta(hours=1))["stale"] is False
        assert refresh_status(cfg, NOW + timedelta(hours=3))["stale"] is True



# ----------------------------------------------------------------------------- lease & heartbeat

class TestLeaseAndHeartbeat:
    """A refresh whose process died (app closed mid-refresh) must not block refreshing for long."""

    def _start(self, cfg, at, started=None):
        conn = get_connection(cfg.db_path)
        migrate(conn)
        run_id = acquire_refresh_run(conn, "manual", started or at)
        conn.execute("UPDATE refresh_runs SET heartbeat_at = ? WHERE id = ?", (at.isoformat(), run_id))
        conn.commit()
        conn.close()
        return run_id

    def test_dead_run_frees_the_lock_after_the_lease(self, cfg):
        self._start(cfg, NOW)
        assert refresh(cfg, [adapter("ashby", [raw()])], now=NOW + timedelta(minutes=2)).status == BUSY
        assert refresh_status(cfg, now=NOW + timedelta(minutes=2))["running"] is not None
        assert refresh_status(cfg, now=NOW + timedelta(minutes=4))["running"] is None
        assert refresh(cfg, [adapter("ashby", [raw()])], now=NOW + timedelta(minutes=4)).status == SUCCESS
        conn = get_connection(cfg.db_path)
        runs = list_refresh_runs(conn)
        conn.close()
        assert [r["status"] for r in runs] == [SUCCESS, "interrupted"]
        assert "no heartbeat" in runs[1]["error"]

    def test_run_still_beating_after_max_runtime_is_treated_as_stuck(self, cfg):
        self._start(cfg, NOW + timedelta(minutes=40), started=NOW)     # fresh heartbeat, 40 min old
        later = NOW + timedelta(minutes=40, seconds=10)
        assert refresh_status(cfg, now=later)["running"] is None
        assert refresh(cfg, [adapter("ashby", [raw()])], now=later).status == SUCCESS
        conn = get_connection(cfg.db_path)
        runs = list_refresh_runs(conn)
        conn.close()
        assert "longer than the maximum" in runs[1]["error"]

    def test_heartbeat_thread_keeps_a_slow_run_alive(self, cfg, monkeypatch):
        import jobsearch.refresh as refresh_mod
        monkeypatch.setattr(refresh_mod, "HEARTBEAT_SECONDS", 0.05)
        clock = {"t": NOW}

        def now_fn():
            clock["t"] += timedelta(seconds=1)
            return clock["t"]

        seen: list[str] = []

        async def slow_discovery(config, conn, **kw):
            # Simulates one slow source: nothing calls on_source_done for a while.
            for _ in range(6):
                await asyncio.sleep(0.05)
                c = get_connection(config.db_path)
                seen.append(c.execute("SELECT heartbeat_at FROM refresh_runs WHERE status = 'running'").fetchone()[0])
                c.close()
            from jobsearch.discovery import DiscoveryResult
            return DiscoveryResult()

        out = run_refresh(cfg, "manual", now_fn=now_fn, discovery=slow_discovery)
        assert out.status == SUCCESS
        assert len(set(seen)) >= 3          # the heartbeat moved while the source was still working

    def test_heartbeat_stops_with_the_run(self, cfg, monkeypatch):
        import jobsearch.refresh as refresh_mod
        monkeypatch.setattr(refresh_mod, "HEARTBEAT_SECONDS", 0.02)
        before = {t.name for t in threading.enumerate()}
        refresh(cfg, [adapter("ashby", [raw()])])
        time.sleep(0.1)
        leftover = {t.name for t in threading.enumerate()} - before
        assert not any(name.startswith("refresh-heartbeat") for name in leftover)

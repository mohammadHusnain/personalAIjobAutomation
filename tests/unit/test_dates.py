"""Posting timestamps and the 24h / 7 / 14 / 21 / 30-day windows (fixed clock, no network)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from jobsearch.db import get_connection, insert_job, migrate, search_jobs_page
from jobsearch.eligibility import REJECTED, UNVERIFIED, ELIGIBLE, classify_date
from jobsearch.models import Job
from jobsearch.sources.normalize import canonicalize_url, normalize_timestamp

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)


class TestNormalizeTimestamp:
    @pytest.mark.parametrize("raw,expected,precision", [
        ("2026-12-01", "2026-11-30T19:00:00+00:00", "date"),           # 00:00 Asia/Karachi
        ("2026-12-01T10:15:00Z", "2026-12-01T10:15:00+00:00", "datetime"),
        ("2026-12-01T10:15:00.123+05:00", "2026-12-01T05:15:00+00:00", "datetime"),
        ("2026-11-20 09:32:37 UTC", "2026-11-20T09:32:37+00:00", "datetime"),   # Recruitee
        ("2026-12-04T16:53:08", "2026-12-04T16:53:08+00:00", "datetime"),       # Remotive, no offset = UTC
        ("1764936000000", "2025-12-05T12:00:00+00:00", "datetime"),             # Lever epoch ms
        ("", "", "unknown"), ("soon", "", "unknown"), ("2026-13-45", "", "unknown"),
    ])
    def test_cases(self, raw, expected, precision):
        assert normalize_timestamp(raw) == (expected, precision)

    def test_date_only_uses_configured_timezone(self):
        assert normalize_timestamp("2026-12-01", "UTC") == ("2026-12-01T00:00:00+00:00", "date")

    def test_canonical_url(self):
        assert canonicalize_url("https://WWW.Ex.com/a/b/?utm_source=x&gh_src=1&id=7#top") == "https://ex.com/a/b?id=7"
        assert canonicalize_url("javascript:alert(1)") == ""


def _job(i, posted_at, status="New"):
    return Job(job_id=f"j{i}", dedup_key=f"k{i}", company="Acme", title=f"React Developer {i}",
               location="Lahore", status=status, posted_at=posted_at,
               posted_precision="datetime" if posted_at else "unknown")


@pytest.fixture
def conn(tmp_path):
    c = get_connection(tmp_path / "t.db")
    migrate(c)
    ages_hours = [1, 23.9, 24.1, 24 * 6.9, 24 * 7.1, 24 * 13.9, 24 * 20.9, 24 * 29.9, 24 * 30.1]
    for i, h in enumerate(ages_hours):
        insert_job(c, _job(i, (NOW - timedelta(hours=h)).isoformat(timespec="seconds")))
    insert_job(c, _job(99, ""))                     # unknown posting date
    yield c
    c.close()


class TestWindows:
    @pytest.mark.parametrize("days,expected", [(1, 2), (7, 4), (14, 6), (21, 7), (30, 8)])
    def test_window_boundaries(self, conn, days, expected):
        since = (NOW - timedelta(days=days)).isoformat(timespec="seconds")
        rows, total = search_jobs_page(conn, posted_since=since, limit=100)
        assert total["total"] == expected == len(rows)

    def test_unknown_dates_never_in_a_window(self, conn):
        since = (NOW - timedelta(days=30)).isoformat(timespec="seconds")
        rows, _ = search_jobs_page(conn, posted_since=since, limit=100)
        assert "j99" not in {r["job_id"] for r in rows}

    def test_paging_and_sort(self, conn):
        since = (NOW - timedelta(days=30)).isoformat(timespec="seconds")
        first, total = search_jobs_page(conn, posted_since=since, sort="posted", limit=3, offset=0)
        second, _ = search_jobs_page(conn, posted_since=since, sort="posted", limit=3, offset=3)
        assert total["total"] == 8 and [r["job_id"] for r in first] == ["j0", "j1", "j2"]
        assert [r["job_id"] for r in second] == ["j3", "j4", "j5"]


class TestClassifyDate:
    def test_rules(self):
        from types import SimpleNamespace
        cfg = SimpleNamespace(settings=SimpleNamespace(refresh={"max_age_days": 30}, timezone="Asia/Karachi"))
        assert classify_date(_job(1, (NOW - timedelta(days=29)).isoformat()), cfg, NOW)[0] == ELIGIBLE
        assert classify_date(_job(1, (NOW - timedelta(days=31)).isoformat()), cfg, NOW)[0] == REJECTED
        assert classify_date(_job(1, ""), cfg, NOW)[0] == UNVERIFIED

    def test_max_age_can_be_lowered_not_raised(self):
        from types import SimpleNamespace
        old = _job(1, (NOW - timedelta(days=40)).isoformat())
        cfg = SimpleNamespace(settings=SimpleNamespace(refresh={"max_age_days": 90}, timezone="UTC"))
        assert classify_date(old, cfg, NOW)[0] == REJECTED       # capped at 30
        cfg.settings.refresh["max_age_days"] = 7
        assert classify_date(_job(1, (NOW - timedelta(days=10)).isoformat()), cfg, NOW)[0] == REJECTED


class TestApiWindow:
    def test_default_is_24h_and_clamped_to_30(self, tmp_project):
        from jobsearch.config import load_config
        from jobsearch.web.app import create_app
        cfg = load_config(tmp_project)
        c = get_connection(cfg.db_path)
        migrate(c)
        now = datetime.now(timezone.utc)
        for i, days in enumerate([0.2, 3, 25, 40]):
            insert_job(c, _job(i, (now - timedelta(days=days)).isoformat(timespec="seconds")))
        c.close()
        client = create_app(cfg).test_client()
        get = lambda q="": client.get(f"/api/jobs{q}").get_json()
        assert get()["total"] == 1 and get()["posted_within"] == 1
        assert get("?posted_within=7")["total"] == 2
        assert get("?posted_within=30")["total"] == 3
        assert get("?posted_within=365")["total"] == 3 and get("?posted_within=365")["posted_within"] == 30
        assert client.get("/api/jobs?posted_within=abc").status_code == 400

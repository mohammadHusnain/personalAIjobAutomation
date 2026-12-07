"""Visited-job tracking: persistence, repeat visits, separation from the application lifecycle,
survival across refreshes / restarts / migrations, and the combined Jobs filters.
Mocked sources and a controllable clock; no network, nothing is sent or submitted."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from jobsearch.config import load_config
from jobsearch.db import (
    MIGRATIONS, _apply_script, get_application, get_connection, get_job, get_status_log, get_visit,
    get_visits, insert_job, migrate, record_visit, schema_version, search_jobs_page,
)
from jobsearch.models import Job
from jobsearch.web.app import create_app
from tests.unit.test_refresh import NOW, adapter, discover, raw, refresh

H = {"X-Jobsearch": "1"}


@pytest.fixture
def cfg(tmp_project: Path):
    c = load_config(tmp_project)
    c.settings.rate_limit["min_interval_seconds"] = 0
    return c


@pytest.fixture
def conn(cfg):
    c = get_connection(cfg.db_path)
    migrate(c)
    yield c
    c.close()


@pytest.fixture
def client(cfg):
    app = create_app(cfg)
    app.config["TESTING"] = True
    return app.test_client()


def _ago(hours: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")


def _job(i: int, **kw) -> Job:
    base = dict(job_id=f"j{i}", dedup_key=f"k|{i}", company=f"Co{i}", title="Junior React Developer",
                location="Lahore", status="New", discovered_at=_ago(72), posted_at=_ago(2 + i),
                posted_precision="datetime", role_family="frontend",
                country_eligibility="lahore_onsite", source="greenhouse",
                official_job_url=f"https://jobs.example.com/{i}")
    base.update(kw)
    return Job(**base)


def _seed(cfg, *jobs: Job) -> None:
    c = get_connection(cfg.db_path)
    migrate(c)
    for j in jobs:
        insert_job(c, j)
    c.close()


def visit(client, job_id: str):
    return client.post(f"/api/jobs/{job_id}/visit", json={}, headers=H)


# ----------------------------------------------------------------------------- storage

class TestRecordVisit:
    def test_first_visit(self, conn):
        insert_job(conn, _job(1))
        v = record_visit(conn, "j1", "https://jobs.example.com/1", "2026-12-07T10:00:00+00:00")
        assert v["visit_count"] == 1
        assert v["first_visited_at"] == v["last_visited_at"] == "2026-12-07T10:00:00+00:00"
        assert v["url"] == "https://jobs.example.com/1"

    def test_repeat_visit_keeps_first_and_updates_last_and_count(self, conn):
        insert_job(conn, _job(1))
        record_visit(conn, "j1", "https://jobs.example.com/1", "2026-12-07T10:00:00+00:00")
        record_visit(conn, "j1", "https://jobs.example.com/1", "2026-12-07T11:00:00+00:00")
        v = record_visit(conn, "j1", "https://jobs.example.com/1", "2026-12-08T09:30:00+00:00")
        assert v["visit_count"] == 3
        assert v["first_visited_at"] == "2026-12-07T10:00:00+00:00"
        assert v["last_visited_at"] == "2026-12-08T09:30:00+00:00"

    def test_only_that_job_is_marked(self, conn):
        insert_job(conn, _job(1))
        insert_job(conn, _job(2, title="Junior React Developer"))   # similar job elsewhere
        record_visit(conn, "j1", "https://jobs.example.com/1", "2026-12-07T10:00:00+00:00")
        assert get_visit(conn, "j2") is None
        assert set(get_visits(conn, ["j1", "j2"])) == {"j1"}

    def test_visit_never_touches_status_log_or_application(self, conn):
        from jobsearch.tracker import transition_job
        insert_job(conn, _job(1))
        transition_job(conn, "j1", "Shortlisted")
        before_log = [e.to_dict() for e in get_status_log(conn, "j1")]
        record_visit(conn, "j1", "https://jobs.example.com/1", "2026-12-07T10:00:00+00:00")
        assert get_job(conn, "j1").status == "Shortlisted"
        assert [e.to_dict() for e in get_status_log(conn, "j1")] == before_log
        assert get_application(conn, "j1") is None

    def test_unknown_job_rejected_by_foreign_key(self, conn):
        with pytest.raises(sqlite3.IntegrityError):
            record_visit(conn, "nope", "https://x.example/", "2026-12-07T10:00:00+00:00")


# ----------------------------------------------------------------------------- persistence

class TestVisitsSurvive:
    def test_backend_restart(self, cfg, conn):
        insert_job(conn, _job(1))
        record_visit(conn, "j1", "https://jobs.example.com/1", "2026-12-07T10:00:00+00:00")
        conn.close()
        reopened = get_connection(cfg.db_path)
        migrate(reopened)                                   # what a restart does
        assert get_visit(reopened, "j1")["visit_count"] == 1
        reopened.close()

    def test_refresh_updates_and_reverification_keep_visit(self, cfg, conn):
        jid = discover(cfg, conn, [adapter("ashby", [raw()])]).new_jobs[0].job_id
        record_visit(conn, jid, "https://jobs.example.com/acme/101", "2026-12-07T10:30:00+00:00")
        record_visit(conn, jid, "https://jobs.example.com/acme/101", "2026-12-07T11:00:00+00:00")
        # unchanged re-check, then a real change at the source, through the full refresh path
        discover(cfg, conn, [adapter("ashby", [raw()])], now=NOW + timedelta(hours=2))
        out = refresh(cfg, [adapter("ashby", [raw(title="Junior React Developer (Next.js)")])],
                      now=NOW + timedelta(hours=4))
        assert out.status == "success"
        assert get_job(conn, jid).title == "Junior React Developer (Next.js)"
        v = get_visit(conn, jid)
        assert v["visit_count"] == 2
        assert v["first_visited_at"] == "2026-12-07T10:30:00+00:00"
        assert v["last_visited_at"] == "2026-12-07T11:00:00+00:00"
        assert get_job(conn, jid).status == "New"           # visiting never changed it

    def test_cross_source_duplicate_shares_one_visit(self, cfg, conn):
        jid = discover(cfg, conn, [adapter("ashby", [raw()])]).new_jobs[0].job_id
        record_visit(conn, jid, "https://jobs.example.com/acme/101", "2026-12-07T10:30:00+00:00")
        dup = raw(source="lever", job_id="L-9", url="https://jobs.lever.co/acme/L-9")
        result = discover(cfg, conn, [adapter("lever", [dup])], now=NOW + timedelta(hours=2))
        assert result.total_new == 0
        assert get_visit(conn, jid)["visit_count"] == 1
        assert conn.execute("SELECT COUNT(*) FROM job_visits").fetchone()[0] == 1

    def test_migration_from_v2_keeps_jobs_and_adds_table(self, tmp_path):
        path = tmp_path / "v2.db"
        raw_conn = sqlite3.connect(str(path))
        raw_conn.execute("CREATE TABLE schema_version (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
        _apply_script(raw_conn, MIGRATIONS[0])
        _apply_script(raw_conn, MIGRATIONS[1])
        raw_conn.execute("INSERT INTO schema_version VALUES (1, 'x'), (2, 'y')")
        raw_conn.execute("INSERT INTO jobs (job_id, dedup_key, company, title, status) "
                         "VALUES ('a', 'k', 'Acme', 'Dev', 'Applied')")
        raw_conn.commit()
        raw_conn.close()
        c = get_connection(path)
        migrate(c)
        assert schema_version(c) == len(MIGRATIONS)
        assert get_job(c, "a").status == "Applied"
        record_visit(c, "a", "https://x.example/a", "2026-12-07T10:00:00+00:00")
        migrate(c)                                          # idempotent
        assert get_visit(c, "a")["visit_count"] == 1
        c.close()


# ----------------------------------------------------------------------------- API

class TestVisitApi:
    def test_records_and_returns_visit(self, client, cfg):
        _seed(cfg, _job(1))
        r = visit(client, "j1")
        assert r.status_code == 200
        v = r.get_json()["visit"]
        assert v["visited"] is True and v["visit_count"] == 1 and v["first_visited_at"]
        assert visit(client, "j1").get_json()["visit"]["visit_count"] == 2

    def test_url_comes_from_stored_job_not_request(self, client, cfg):
        _seed(cfg, _job(1))
        client.post("/api/jobs/j1/visit", json={"url": "javascript:alert(1)"}, headers=H)
        c = get_connection(cfg.db_path)
        assert get_visit(c, "j1")["url"] == "https://jobs.example.com/1"
        c.close()

    def test_unsafe_stored_url_is_rejected_and_not_recorded(self, client, cfg):
        _seed(cfg, _job(1, official_job_url="javascript:alert(1)", application_url=""))
        r = visit(client, "j1")
        assert r.status_code == 400
        c = get_connection(cfg.db_path)
        assert get_visit(c, "j1") is None
        c.close()

    def test_falls_back_to_application_url(self, client, cfg):
        _seed(cfg, _job(1, official_job_url="", application_url="https://apply.example.com/1"))
        assert visit(client, "j1").status_code == 200

    def test_unknown_or_malformed_job_is_404(self, client, cfg):
        _seed(cfg, _job(1))
        assert visit(client, "missing").status_code == 404
        assert visit(client, "bad%24id").status_code == 404

    def test_requires_csrf_header(self, client, cfg):
        _seed(cfg, _job(1))
        assert client.post("/api/jobs/j1/visit", json={}).status_code == 403

    def test_status_and_application_unchanged(self, client, cfg):
        _seed(cfg, _job(1, status="Shortlisted"))
        visit(client, "j1")
        d = client.get("/api/jobs/j1").get_json()
        assert d["job"]["status"] == "Shortlisted" and d["application"] is None
        assert d["history"] == [] and d["visit"]["visited"] is True

    def test_list_and_summary_show_visit(self, client, cfg):
        _seed(cfg, _job(1), _job(2))
        visit(client, "j1")
        items = {i["job_id"]: i for i in client.get("/api/jobs").get_json()["items"]}
        assert items["j1"]["visited"] and items["j1"]["visit_count"] == 1
        assert not items["j2"]["visited"] and items["j2"]["visit_count"] == 0


# ----------------------------------------------------------------------------- combined filters

def ids(client, query: str) -> set[str]:
    return {i["job_id"] for i in client.get(f"/api/jobs?{query}").get_json()["items"]}


@pytest.fixture
def mixed(cfg, client):
    _seed(
        cfg,
        _job(1, experience_months=6),                                           # FE, 0-1, onsite
        _job(2, experience_months=18, role_family="backend", title="Backend Developer"),
        _job(3, experience_months=None, country_eligibility="lahore_hybrid"),  # junior, no years
        _job(4, experience_months=24, role_family="fullstack", country_eligibility="remote_pk",
             source="lever"),
        _job(5, experience_months=36),                                          # over the cap
        _job(6, experience_months=12, role_family="product", posted_at=_ago(24 * 10)),
        _job(7, experience_months=48, status="Ineligible"),
        _job(8, experience_months=6, discovered_at=_ago(3)),                    # found today
        _job(9, experience_months=None, status="Ineligible", title="Senior Solutions Engineer"),
    )
    visit(client, "j1")
    visit(client, "j4")
    return client


class TestCombinedFilters:
    def test_role(self, mixed):
        assert ids(mixed, "role_family=backend") == {"j2"}

    def test_experience_buckets_and_unknown_years_in_every_bucket(self, mixed):
        assert ids(mixed, "experience=0-1") == {"j1", "j3", "j8"}
        assert ids(mixed, "experience=1-2") == {"j2", "j3", "j4"}
        assert ids(mixed, "experience=0-2") == {"j1", "j2", "j3", "j4", "j8"}
        assert ids(mixed, "experience=0-1&posted_within=30") == {"j1", "j3", "j6", "j8"}

    def test_two_year_cap_cannot_be_bypassed(self, mixed):
        for q in ("", "all=1", "status=Ineligible", "status=New", "experience=bogus",
                  "q=Junior", "sort=posted", "posted_within=30", "visited=no"):
            got = ids(mixed, q)
            assert not {"j5", "j7", "j9"} & got, q

    def test_ineligible_never_listed_but_detail_still_opens(self, mixed):
        data = mixed.get("/api/jobs?status=Ineligible&all=1&posted_within=30").get_json()
        assert data["items"] == [] and "Ineligible" not in data["statuses"]
        assert mixed.get("/api/jobs/j9").status_code == 200

    def test_thirty_day_cap(self, mixed):
        assert "j6" in ids(mixed, "posted_within=30")
        assert "j6" not in ids(mixed, "posted_within=7")
        assert ids(mixed, "posted_within=999") == ids(mixed, "posted_within=30")

    def test_visited_filter(self, mixed):
        assert ids(mixed, "visited=yes") == {"j1", "j4"}
        assert ids(mixed, "visited=no") == {"j2", "j3", "j8"}

    def test_everything_combined(self, mixed):
        q = "role_family=frontend&location_class=lahore_onsite&experience=0-1&posted_within=7" \
            "&source=greenhouse&visited=no"
        assert ids(mixed, q) == {"j8"}
        assert ids(mixed, q + "&q=Co8") == {"j8"}
        assert ids(mixed, q + "&q=Co1") == set()
        assert ids(mixed, "role_family=frontend&visited=yes&location_class=lahore_onsite") == {"j1"}
        assert ids(mixed, "role_family=fullstack&source=lever&location_class=remote_pk") == {"j4"}

    def test_counts_match_filtered_set(self, mixed):
        data = mixed.get("/api/jobs?role_family=frontend").get_json()
        assert data["total"] == 3                      # j1, j3, j8
        assert data["visited_count"] == 1              # j1
        assert data["new_count"] == 1                  # j8 found 3h ago
        new = {i["job_id"]: i["is_new"] for i in data["items"]}
        assert new == {"j1": False, "j3": False, "j8": True}

    def test_paging_respects_filters(self, mixed):
        p1 = mixed.get("/api/jobs?visited=no&page_size=2&page=1&sort=posted").get_json()
        p2 = mixed.get("/api/jobs?visited=no&page_size=2&page=2&sort=posted").get_json()
        assert p1["total"] == p2["total"] == 3
        got = [i["job_id"] for i in p1["items"] + p2["items"]]
        assert sorted(got) == ["j2", "j3", "j8"] and len(set(got)) == 3

    def test_unknown_filter_values_are_ignored_not_injected(self, mixed):
        everything = ids(mixed, "")
        assert ids(mixed, "role_family=x'%20OR%201=1--") == everything
        assert ids(mixed, "visited=maybe") == everything

    def test_source_labels(self, mixed):
        data = mixed.get("/api/jobs").get_json()
        assert set(data["source_labels"]) == set(data["sources"])
        assert all(isinstance(v, str) and v for v in data["source_labels"].values())


def test_new_marker_is_stable_across_refreshes(cfg, conn):
    """discovered_at never moves, so a job doesn't come back as new after later refreshes."""
    jid = discover(cfg, conn, [adapter("ashby", [raw()])]).new_jobs[0].job_id
    first = get_job(conn, jid).discovered_at
    with patch("jobsearch.discovery._ensure_registered"):
        for h in (2, 4, 6):
            discover(cfg, conn, [adapter("ashby", [raw()])], now=NOW + timedelta(hours=h))
    assert get_job(conn, jid).discovered_at == first
    rows, counts = search_jobs_page(conn, new_since=(NOW + timedelta(hours=25)).isoformat())
    assert counts["new"] == 0 and counts["total"] == 1

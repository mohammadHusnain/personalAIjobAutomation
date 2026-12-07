"""Saved bookmarks, dashboard overview figures, refresh history and the read-only settings view.
No network; the Windows scheduler query is replaced with a stub."""

from __future__ import annotations

import json
from datetime import timedelta
from unittest.mock import patch

import pytest

from jobsearch.db import (
    get_connection, get_job, get_saved_at, get_status_log, get_visit, insert_job, migrate,
    save_job, search_jobs_page, unsave_job,
)
from tests.unit.test_refresh import NOW, adapter, discover, raw, refresh
from tests.unit.test_visits import H, _ago, _job, _seed, cfg, client, conn, ids, visit  # noqa: F401


def save(client, job_id):
    return client.post(f"/api/jobs/{job_id}/save", json={}, headers=H)


def unsave(client, job_id):
    return client.delete(f"/api/jobs/{job_id}/save", headers=H)


class TestSaveStorage:
    def test_save_is_idempotent_and_keeps_first_time(self, conn):
        insert_job(conn, _job(1))
        first = save_job(conn, "j1", "2026-12-07T10:00:00+00:00")
        again = save_job(conn, "j1", "2026-12-08T10:00:00+00:00")
        assert first == again == "2026-12-07T10:00:00+00:00"
        unsave_job(conn, "j1")
        assert get_saved_at(conn, "j1") == ""

    def test_save_touches_nothing_else(self, conn):
        insert_job(conn, _job(1))
        save_job(conn, "j1", "2026-12-07T10:00:00+00:00")
        assert get_job(conn, "j1").status == "New"
        assert get_status_log(conn, "j1") == [] and get_visit(conn, "j1") is None

    def test_survives_refresh_update_and_restart(self, cfg, conn):
        jid = discover(cfg, conn, [adapter("ashby", [raw()])]).new_jobs[0].job_id
        save_job(conn, jid, "2026-12-07T10:30:00+00:00")
        refresh(cfg, [adapter("ashby", [raw(title="Junior React Developer (Next.js)")])],
                now=NOW + timedelta(hours=2))
        conn.close()
        again = get_connection(cfg.db_path)
        migrate(again)
        assert get_saved_at(again, jid) == "2026-12-07T10:30:00+00:00"
        assert get_job(again, jid).status == "New"
        again.close()


class TestSaveApi:
    def test_save_and_unsave(self, client, cfg):
        _seed(cfg, _job(1))
        r = save(client, "j1")
        assert r.status_code == 200 and r.get_json()["saved"] is True and r.get_json()["saved_at"]
        item = client.get("/api/jobs").get_json()["items"][0]
        assert item["saved"] is True and item["saved_at"]
        assert client.get("/api/jobs/j1").get_json()["saved_at"]
        assert unsave(client, "j1").get_json()["saved"] is False
        assert client.get("/api/jobs").get_json()["items"][0]["saved"] is False

    def test_requires_csrf_header_and_known_job(self, client, cfg):
        _seed(cfg, _job(1))
        assert client.post("/api/jobs/j1/save", json={}).status_code == 403
        assert client.delete("/api/jobs/j1/save").status_code == 403
        assert save(client, "nope").status_code == 404

    def test_status_application_and_visits_unchanged(self, client, cfg):
        _seed(cfg, _job(1, status="Shortlisted"))
        save(client, "j1")
        d = client.get("/api/jobs/j1").get_json()
        assert d["job"]["status"] == "Shortlisted" and d["application"] is None
        assert d["history"] == [] and d["visit"]["visited"] is False


@pytest.fixture
def mixed(cfg, client):
    _seed(
        cfg,
        _job(1, experience_months=6),
        _job(2, experience_months=18, role_family="backend"),
        _job(3, experience_months=None, country_eligibility="lahore_hybrid", source="lever"),
        _job(4, experience_months=36),                                   # over the cap
        _job(5, status="Ineligible"),
        _job(6, posted_at=_ago(24 * 40)),                                # older than 30 days
        _job(7, status="Unverified"),
        _job(8, discovered_at=_ago(2)),                                  # found today
    )
    save(client, "j1")
    save(client, "j2")
    save(client, "j4")      # saved but hidden by the cap: must not leak into lists or counts
    visit(client, "j2")
    return client


class TestSavedFilterAndSorts:
    def test_saved_filter_combines(self, mixed):
        assert ids(mixed, "saved=yes") == {"j1", "j2"}
        assert ids(mixed, "saved=no") == {"j3", "j7", "j8"}          # j7: Needs check
        assert ids(mixed, "saved=no&hide_inactive=1") == {"j3", "j8"}
        assert ids(mixed, "saved=yes&visited=no") == {"j1"}
        assert ids(mixed, "saved=yes&role_family=backend") == {"j2"}
        assert ids(mixed, "saved=maybe") == ids(mixed, "")

    def test_scored_band(self, mixed):
        assert ids(mixed, "band=scored") == set()
        assert ids(mixed, "band=unscored") == ids(mixed, "")

    def test_visited_and_saved_sorts(self, mixed):
        first = mixed.get("/api/jobs?sort=visited").get_json()["items"][0]["job_id"]
        assert first == "j2"
        order = [i["job_id"] for i in mixed.get("/api/jobs?sort=saved").get_json()["items"]]
        assert set(order[:2]) == {"j1", "j2"}

    def test_saved_count(self, mixed):
        data = mixed.get("/api/jobs").get_json()
        assert data["saved_count"] == 2 and data["visited_count"] == 1


class TestOverview:
    def test_figures_match_the_jobs_list(self, mixed):
        s = mixed.get("/api/summary").get_json()
        jobs = mixed.get("/api/jobs?posted_within=30&hide_inactive=1").get_json()
        assert s["eligible"] == jobs["total"] == 4                 # j1, j2, j3, j8
        assert s["saved"] == 2 and s["visited"] == 1 and s["unvisited"] == 3
        assert s["new_24h"] == 1
        assert s["distribution"]["role"] == {"frontend": 3, "backend": 1}
        assert s["distribution"]["source"] == {"greenhouse": 3, "lever": 1}
        assert s["distribution"]["location"] == {"lahore_onsite": 3, "lahore_hybrid": 1}
        assert s["distribution"]["experience"] == {"0–1 years": 1, "1–2 years": 1, "Not stated": 2}
        assert {j["job_id"] for j in s["recent_jobs"]} == {"j1", "j2", "j3", "j8"}
        assert s["recent_jobs"][0]["job_id"] == "j8"                # newest found first
        assert s["source_labels"]["greenhouse"]

    def test_activity_feed(self, mixed):
        kinds = [a["kind"] for a in mixed.get("/api/summary").get_json()["activity"]]
        assert "visit" in kinds and "save" in kinds

    def test_existing_summary_fields_unchanged(self, mixed):
        s = mixed.get("/api/summary").get_json()
        for key in ("total", "counts", "unscored", "high_priority", "awaiting_approval",
                    "ready_to_apply", "applied", "follow_ups_due", "last_discovered_at", "top",
                    "unverified", "recent", "statuses"):
            assert key in s


class TestRefreshRunsAndSettings:
    def test_runs_listed_with_duration(self, cfg, client):
        refresh(cfg, [adapter("ashby", [raw()])])
        items = client.get("/api/refresh/runs").get_json()["items"]
        assert len(items) == 1 and items[0]["status"] == "success"
        assert items[0]["summary"]["new"] == 1 and items[0]["duration_seconds"] is not None

    def test_settings_are_read_only_and_allowlisted(self, client):
        fake = {"installed": "yes", "Status": "Ready", "Next Run Time": "x", "Last Run Time": "y",
                "Last Result": "0", "Task To Run": r"C:\secret\pythonw.exe", "Start In": r"C:\Users\me"}
        with patch("jobsearch.web.app.scheduler_status", return_value=fake):
            r = client.get("/api/settings")
        body = json.dumps(r.get_json())
        assert r.status_code == 200
        assert "pythonw" not in body and "Users" not in body           # no paths
        assert r.get_json()["schedule"]["installed"] is True
        assert r.get_json()["rules"]["experience_months_max"] <= 24
        assert client.post("/api/settings", json={}, headers=H).status_code in (404, 405)

    def test_settings_never_include_profile_facts(self, client, cfg):
        with patch("jobsearch.web.app.scheduler_status", return_value={"installed": "no"}):
            body = json.dumps(client.get("/api/settings").get_json())
        assert cfg.profile.current_role not in body


def test_search_counts_include_saved(conn):
    insert_job(conn, _job(1))
    save_job(conn, "j1", "2026-12-07T10:00:00+00:00")
    _, counts = search_jobs_page(conn)
    assert counts["saved"] == 1


def test_applications_endpoint_lists_pipeline_jobs(client, cfg):
    """Regression: /api/applications raised NameError (search_jobs import dropped) and no test caught it."""
    _seed(cfg, _job(1, status="Preparing"), _job(2, status="Applied"), _job(3))
    r = client.get("/api/applications")
    assert r.status_code == 200
    got = {i["job_id"]: i for i in r.get_json()["items"]}
    assert set(got) == {"j1", "j2"}
    assert "cover_note_ready" in got["j1"] and "application" in got["j2"]

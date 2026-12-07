"""Tests for the local web UI API (Flask test client, temp project, no network)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
import threading
import time
from pathlib import Path

import pytest

from jobsearch.config import load_config
from jobsearch.db import get_connection, insert_job, migrate
from jobsearch.discovery import DiscoveryResult
from jobsearch.evaluation import _DIMENSIONS
from jobsearch.models import Job
from jobsearch.web import app as web_app
from jobsearch.web.app import create_app

H = {"X-Jobsearch": "1"}


@pytest.fixture
def cfg(tmp_project: Path):
    return load_config(tmp_project)


@pytest.fixture
def client(cfg):
    app = create_app(cfg)
    app.config["TESTING"] = True
    return app.test_client()


def _hours_ago(hours: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")


def _seed(cfg, *jobs: dict) -> None:
    conn = get_connection(cfg.db_path)
    migrate(conn)
    for i, kw in enumerate(jobs):
        base = dict(job_id=f"job{i}", dedup_key=f"k|{i}", company="Acme", title="Dev",
                    location="Lahore", status="New", discovered_at=f"2026-12-0{i + 1}T00:00:00",
                    posted_at=_hours_ago(2 + i), posted_precision="datetime",
                    official_job_url="https://acme.example/jobs/1",
                    application_url="https://acme.example/jobs/1/apply")
        base.update(kw)
        insert_job(conn, Job(**base))
    conn.close()


def post(client, url, data=None, headers=H):
    return client.post(url, json=data if data is not None else {}, headers=headers)


# ---------------------------------------------------------------------------
# Request guard (CSRF / DNS rebinding)
# ---------------------------------------------------------------------------

class TestGuard:
    def test_rejects_foreign_host_header(self, client):
        assert client.get("/api/summary", headers={"Host": "evil.example"}).status_code == 403

    def test_post_requires_custom_header(self, client, cfg):
        _seed(cfg, {})
        r = client.post("/api/jobs/job0/status", json={"status": "Shortlisted"})
        assert r.status_code == 403

    def test_post_from_foreign_origin_blocked(self, client, cfg):
        _seed(cfg, {})
        r = post(client, "/api/jobs/job0/status", {"status": "Shortlisted"},
                 headers={**H, "Origin": "https://evil.example"})
        assert r.status_code == 403

    def test_post_from_local_dev_origin_allowed(self, client, cfg):
        _seed(cfg, {})
        r = post(client, "/api/jobs/job0/status", {"status": "Shortlisted"},
                 headers={**H, "Origin": "http://localhost:5173"})
        assert r.status_code == 200

    def test_unknown_api_endpoint_is_json_404(self, client):
        r = client.get("/api/nope")
        assert r.status_code == 404 and r.is_json


# ---------------------------------------------------------------------------
# Read endpoints
# ---------------------------------------------------------------------------

class TestReads:
    def test_summary_empty(self, client):
        data = client.get("/api/summary").get_json()
        assert data["total"] == 0 and data["unscored"] == 0 and data["top"] == []

    def test_summary_counts(self, client, cfg):
        _seed(cfg, {}, {"status": "Preparing"}, {"status": "Applied"})
        data = client.get("/api/summary").get_json()
        assert data["total"] == 3
        assert data["unscored"] == 1
        assert data["awaiting_approval"] == 1 and data["applied"] == 1

    def test_jobs_list_has_scores_links_and_blockers(self, client, cfg):
        _seed(cfg, {"title": "Junior React Developer", "description_summary": "React Node.js"},
              {"title": "Senior Engineer", "experience_range": "5+ years"})
        items = client.get("/api/jobs").get_json()["items"]
        assert items[0]["title"] == "Junior React Developer"
        senior = next(i for i in items if i["title"] == "Senior Engineer")
        assert senior["blockers"] and senior["score"] is None
        assert all(i["pre_score"] is not None for i in items)
        assert items[0]["application_url"].startswith("https://")

    def test_jobs_filters(self, client, cfg):
        _seed(cfg, {"title": "React Dev", "source": "workable"},
              {"title": "Accountant", "source": "mustakbil", "status": "Closed"})
        assert [i["title"] for i in client.get("/api/jobs?q=react").get_json()["items"]] == ["React Dev"]
        assert len(client.get("/api/jobs?source=mustakbil").get_json()["items"]) == 1
        assert len(client.get("/api/jobs?hide_inactive=1").get_json()["items"]) == 1
        assert len(client.get("/api/jobs?band=unscored").get_json()["items"]) == 2
        assert client.get("/api/jobs").get_json()["sources"] == ["mustakbil", "workable"]

    def test_search_wildcards_are_literal(self, client, cfg):
        _seed(cfg, {"title": "Dev"})
        assert client.get("/api/jobs?q=%25").get_json()["items"] == []

    def test_job_detail(self, client, cfg):
        _seed(cfg, {})
        data = client.get("/api/jobs/job0").get_json()
        assert data["job"]["job_id"] == "job0"
        assert "Shortlisted" in data["allowed_transitions"]
        assert "Approved" not in data["allowed_transitions"]
        assert data["pack"] == {"exists": False, "cover_note": "", "cover_note_ready": False}

    @pytest.mark.parametrize("bad", ["nope", "..%2F..%2Fconfig", "a" * 80])
    def test_job_detail_404(self, client, bad):
        assert client.get(f"/api/jobs/{bad}").status_code == 404

    def test_sources_has_manual_links_without_network(self, client):
        data = client.get("/api/sources").get_json()
        names = {s["name"] for s in data["items"]}
        assert {"mustakbil", "workable", "rozee"} <= names
        assert data["manual_links"]["rozee"][0].startswith("https://www.rozee.pk/")

    def test_reports(self, client):
        assert "Daily Digest" in client.get("/api/reports/daily").get_json()["markdown"]
        assert "Weekly Summary" in client.get("/api/reports/weekly").get_json()["markdown"]
        assert client.get("/api/reports/monthly").status_code == 404


# ---------------------------------------------------------------------------
# Workflow + approval gates through the API
# ---------------------------------------------------------------------------

class TestWorkflow:
    def test_full_flow_with_gates(self, client, cfg):
        _seed(cfg, {})
        assert post(client, "/api/jobs/job0/status", {"status": "shortlisted"}).status_code == 200
        r = post(client, "/api/jobs/job0/prepare")
        assert r.status_code == 200 and r.get_json()["pack"]["exists"]
        assert "UNTRUSTED_JOB_DESCRIPTION" in client.get("/api/jobs/job0/prompt").get_json()["prompt"]

        r = post(client, "/api/jobs/job0/approve", {"note": "ok"})
        assert r.status_code == 409 and "placeholder" in r.get_json()["error"]

        r = client.put("/api/jobs/job0/cover-note", json={"text": "Dear Acme..."}, headers=H)
        assert r.status_code == 200 and r.get_json()["pack"]["cover_note_ready"]

        assert post(client, "/api/jobs/job0/approve", {"note": ""}).status_code == 409
        r = post(client, "/api/jobs/job0/approve", {"note": "checked"})
        assert r.status_code == 200 and r.get_json()["job"]["status"] == "Approved"

        r = post(client, "/api/jobs/job0/record", {"channel": "portal"})
        assert r.get_json()["recorded_status"] == "Submission unconfirmed"
        r = post(client, "/api/jobs/job0/record", {"channel": "portal", "confirmation": "REF-9"})
        data = r.get_json()
        assert data["job"]["status"] == "Applied"
        assert data["application"]["submission_confirmation"] == "REF-9"
        assert [h["to_status"] for h in data["history"]] == [
            "Shortlisted", "Preparing", "Approved", "Submission unconfirmed", "Applied"]

    @pytest.mark.parametrize("target", ["Approved", "Applied", "Submission unconfirmed"])
    def test_status_endpoint_cannot_reach_gated_states(self, client, cfg, target):
        _seed(cfg, {"status": "Preparing"}, {"status": "Approved"})
        for jid in ("job0", "job1"):
            r = post(client, f"/api/jobs/{jid}/status", {"status": target})
            assert r.status_code == 409

    def test_unknown_status(self, client, cfg):
        _seed(cfg, {})
        assert post(client, "/api/jobs/job0/status", {"status": "Hired"}).status_code == 400

    def test_cover_note_only_while_preparing(self, client, cfg):
        _seed(cfg, {})
        r = client.put("/api/jobs/job0/cover-note", json={"text": "x"}, headers=H)
        assert r.status_code == 409

    def test_cover_note_size_limit(self, client, cfg):
        _seed(cfg, {"status": "Shortlisted"})
        post(client, "/api/jobs/job0/prepare")
        r = client.put("/api/jobs/job0/cover-note", json={"text": "x" * 20_001}, headers=H)
        assert r.status_code == 400

    def test_record_requires_approval(self, client, cfg):
        _seed(cfg, {"status": "Preparing"})
        r = post(client, "/api/jobs/job0/record", {"channel": "portal", "confirmation": "X"})
        assert r.status_code == 409

    def test_record_validates_follow_up_days(self, client, cfg):
        _seed(cfg, {"status": "Approved"})
        r = post(client, "/api/jobs/job0/record",
                 {"channel": "portal", "confirmation": "X", "follow_up_days": "7"})
        assert r.status_code == 400

    def test_non_json_body_rejected(self, client, cfg):
        _seed(cfg, {})
        r = client.post("/api/jobs/job0/status", data="status=Shortlisted", headers=H)
        assert r.status_code == 400


# ---------------------------------------------------------------------------
# Scoring, companies, background tasks, SPA
# ---------------------------------------------------------------------------

class TestScoringCompaniesTasks:
    def test_export_then_import(self, client, cfg):
        _seed(cfg, {"title": "React Dev"}, {"title": "Senior", "experience_range": "6 years"})
        exp = post(client, "/api/eval/export", {"limit": 10}).get_json()
        assert exp["count"] == 2 and exp["filename"].startswith("eval_batch_")
        ids = [j["job_id"] for j in json.loads(exp["content"])["jobs"]]
        reply = [{"job_id": i, **{d: 85 for d in _DIMENSIONS}} for i in ids]
        r = post(client, "/api/eval/import", {"text": "```json\n" + json.dumps(reply) + "\n```"})
        assert r.status_code == 200
        assert r.get_json() == {"imported": 2, "skipped": 0, "hard_blocked": 1}
        assert post(client, "/api/eval/export", {"limit": 10}).get_json()["count"] == 0

    def test_import_errors(self, client, cfg):
        _seed(cfg, {})
        assert post(client, "/api/eval/import", {"text": "not json"}).status_code == 400
        r = post(client, "/api/eval/import", {"text": '[{"job_id": "job0"}]'})
        assert r.status_code == 422 and r.get_json()["details"]

    def test_export_limit_validation(self, client):
        assert post(client, "/api/eval/export", {"limit": 0}).status_code == 400

    def test_companies(self, client):
        r = post(client, "/api/companies", {"company": "Acme", "website": "https://acme.example",
                                            "research_notes": "Series A"})
        assert r.status_code == 200 and r.get_json()["careers_checked_date"]
        assert client.get("/api/companies").get_json()["items"][0]["company"] == "Acme"
        assert post(client, "/api/companies", {"company": "X", "website": "javascript:x"}).status_code == 400
        assert post(client, "/api/companies", {"company": ""}).status_code == 400

    def test_refresh_task_runs_and_blocks_concurrent_runs(self, client, monkeypatch):
        gate = threading.Event()

        async def fake_discovery(config, conn, source_filter=None, dry_run=False, **kw):
            gate.wait(5)
            return DiscoveryResult(total_fetched=3, total_new=2, total_duplicate=1)

        monkeypatch.setattr("jobsearch.refresh.run_discovery", fake_discovery)
        assert post(client, "/api/refresh").status_code == 202
        assert post(client, "/api/refresh").status_code == 409     # same refresh still running
        assert post(client, "/api/discover").status_code == 409    # old name is an alias
        assert post(client, "/api/sources/test").status_code == 409
        deadline = time.time() + 3   # the worker thread takes the DB lease right after starting
        while time.time() < deadline and client.get("/api/refresh/status").get_json()["running"] is None:
            time.sleep(0.05)
        assert client.get("/api/refresh/status").get_json()["running"]["trigger"] == "manual"
        gate.set()
        deadline = time.time() + 5
        while time.time() < deadline:
            state = client.get("/api/tasks").get_json()["refresh"]
            if state["status"] != "running":
                break
            time.sleep(0.05)
        assert state["status"] == "done"
        assert state["result"]["status"] == "success" and state["result"]["summary"]["new"] == 2
        status = client.get("/api/refresh/status").get_json()
        assert status["running"] is None and status["last_run"]["status"] == "success"
        assert status["last_run"]["trigger"] == "manual" and status["next_run_at"]

    def test_failed_refresh_is_recorded_not_crashing(self, client, monkeypatch):
        async def boom(*a, **kw):
            raise RuntimeError("network down")

        monkeypatch.setattr("jobsearch.refresh.run_discovery", boom)
        post(client, "/api/refresh")
        deadline = time.time() + 5
        while time.time() < deadline and client.get("/api/tasks").get_json()["refresh"]["status"] == "running":
            time.sleep(0.05)
        state = client.get("/api/tasks").get_json()["refresh"]
        assert state["result"]["status"] == "failed" and "network down" in state["result"]["error"]
        last = client.get("/api/refresh/status").get_json()["last_run"]
        assert last["status"] == "failed" and "network down" in last["error"]

    def test_spa_fallback_and_static_containment(self, client, tmp_path, monkeypatch):
        static = tmp_path / "static"
        (static / "assets").mkdir(parents=True)
        (static / "index.html").write_text("<html>app</html>", encoding="utf-8")
        (static / "assets" / "a.js").write_text("console.log(1)", encoding="utf-8")
        (tmp_path / "secret.txt").write_text("nope", encoding="utf-8")
        monkeypatch.setattr(web_app, "STATIC_DIR", static)
        assert b"app" in client.get("/jobs/abc").data
        assert b"console.log" in client.get("/assets/a.js").data
        assert b"nope" not in client.get("/..%2Fsecret.txt").data

    def test_unbuilt_ui_message(self, client, tmp_path, monkeypatch):
        monkeypatch.setattr(web_app, "STATIC_DIR", tmp_path / "missing")
        r = client.get("/")
        assert r.status_code == 503 and b"npm run build" in r.data


class TestEligibilityViews:
    """Strict eligibility: Unverified jobs stay out of the main list; Lahore Hybrid is its own view."""

    def _seed_mix(self, cfg):
        _seed(cfg,
              {"title": "React Developer", "role_family": "frontend", "country_eligibility": "lahore_onsite"},
              {"title": "Node.js Developer", "role_family": "backend", "country_eligibility": "lahore_hybrid",
               "work_mode": "hybrid"},
              {"title": "Frontend Engineer", "role_family": "frontend", "country_eligibility": "remote_pk",
               "location": "Remote - Worldwide"},
              {"title": "Backend Engineer", "location": "Remote", "status": "Unverified"})

    def test_unverified_hidden_from_main_list(self, client, cfg):
        self._seed_mix(cfg)
        items = client.get("/api/jobs?hide_inactive=1").get_json()["items"]
        assert {i["title"] for i in items} == {"React Developer", "Node.js Developer", "Frontend Engineer"}

    def test_unverified_reachable_by_status(self, client, cfg):
        self._seed_mix(cfg)
        items = client.get("/api/jobs?status=Unverified&hide_inactive=1").get_json()["items"]
        assert [i["title"] for i in items] == ["Backend Engineer"]

    def test_location_class_filter_and_fields(self, client, cfg):
        self._seed_mix(cfg)
        items = client.get("/api/jobs?location_class=lahore_hybrid").get_json()["items"]
        assert [(i["title"], i["role_family"], i["location_class"]) for i in items] == [
            ("Node.js Developer", "backend", "lahore_hybrid")]

    def test_unknown_location_class_ignored(self, client, cfg):
        self._seed_mix(cfg)
        assert client.get("/api/jobs?location_class=drop table").get_json()["total"] == 4

    def test_summary_counts_unverified(self, client, cfg):
        self._seed_mix(cfg)
        assert client.get("/api/summary").get_json()["unverified"] == 1

    def test_manual_links_use_search_roles(self, client, cfg):
        links = client.get("/api/sources").get_json()["manual_links"]
        assert any("MERN" in u for u in links["linkedin"])
        assert all("l=Lahore" in u for u in links["indeed"])

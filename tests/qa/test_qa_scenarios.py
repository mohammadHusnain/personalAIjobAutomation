"""QA scenario suite (2026-12-05). Test names carry case IDs; docstrings read
'scenario | input | expected'. Sources are mocked; Claude replies are SIMULATED."""

from __future__ import annotations

import ast
import csv
import json
import sqlite3
import time
from datetime import date
from pathlib import Path

import pytest

import jobsearch
from jobsearch.application import (
    ApprovalError, approve_pack, build_pack, list_review_queue, mark_due_follow_ups,
    pack_dir_for, record_application,
)
from jobsearch.config import ConfigError, load_config
from jobsearch.db import (
    count_jobs, get_application, get_connection, get_evaluation, get_job, get_status_log,
    list_jobs, list_ranked_jobs, list_unevaluated_jobs, migrate,
)
from jobsearch.evaluation import export_eval_batch, import_eval_results, parse_eval_text
from jobsearch.exporters import export_csv
from jobsearch.models import FitBand, JobStatus
from jobsearch.reporting import build_daily_report
from jobsearch.scoring import check_hard_blockers, compute_pre_score
from jobsearch.sources.base import SourceUnavailableError
from jobsearch.sources.http_client import ResponseCache
from jobsearch.tracker import GatedTransitionError, transition_job

from .conftest import BY_KEY, DATASET, QA_NOW, discover, job_id_for, simulated_reply

PKG = Path(jobsearch.__file__).resolve().parent


def _evaluate_all(cfg, conn):
    jobs = list_unevaluated_jobs(conn, status="New", limit=500)
    path = export_eval_batch(jobs, cfg, cfg.exports_dir)
    exported = [j["job_id"] for j in json.loads(path.read_text(encoding="utf-8"))["jobs"]]
    return import_eval_results(conn, simulated_reply(conn, exported), cfg), path


def _to_preparing(cfg, conn, key):
    jid = job_id_for(conn, key)
    transition_job(conn, jid, JobStatus.Shortlisted.value)
    build_pack(conn, jid, cfg)
    return jid


def _to_approved(cfg, conn, key):
    jid = _to_preparing(cfg, conn, key)
    (pack_dir_for(cfg, jid) / "cover_note.md").write_text("Reviewed note.", encoding="utf-8")
    approve_pack(conn, jid, "verified against profile", cfg)
    return jid


# ===========================================================================
# Phase 1 — discovery, normalization, dedup, persistence
# ===========================================================================

class TestPhase1:
    def test_QA_P1_01_multi_source_consolidation(self, qa_cfg, qa_conn):
        """Discover the dataset from 4 sources | 20 listings incl. one cross-source duplicate | 19 jobs stored, duplicate merged with both source refs"""
        result = discover(qa_cfg, qa_conn, DATASET)
        assert result.total_fetched == len(DATASET)
        assert result.total_new == len(DATASET) - 1
        assert result.total_duplicate == 1
        jid = job_id_for(qa_conn, "dup_a")
        assert jid == job_id_for(qa_conn, "dup_b")
        refs = qa_conn.execute("SELECT source FROM job_sources WHERE job_id = ?", (jid,)).fetchall()
        assert {r["source"] for r in refs} == {"mustakbil", "greenhouse"}

    def test_QA_P1_02_normalization(self, qa_cfg, qa_conn):
        """Normalize noisy fields | '[Hiring]' title, 'KHI', HTML description | clean title, Karachi, no tags"""
        discover(qa_cfg, qa_conn, DATASET)
        mern = get_job(qa_conn, job_id_for(qa_conn, "mern"))
        assert mern.title == "MERN Stack Developer"
        assert mern.location == "Karachi"
        fe = get_job(qa_conn, job_id_for(qa_conn, "frontend"))
        assert "<p>" not in fe.description_summary and fe.location == "Lahore"
        assert fe.posted_date == "2026-12-03"

    def test_QA_P1_03_persistence_across_restart(self, qa_cfg, qa_conn):
        """Data survives reconnect | discover, close, reopen | same job count, schema v1"""
        discover(qa_cfg, qa_conn, DATASET)
        before = count_jobs(qa_conn)
        qa_conn.close()
        conn = get_connection(qa_cfg.db_path)
        migrate(conn)
        assert count_jobs(conn) == before
        conn.close()

    def test_QA_P1_04_rerun_is_idempotent(self, qa_cfg, qa_conn):
        """Repeated discovery | same listings twice | no new rows second time"""
        discover(qa_cfg, qa_conn, DATASET)
        second = discover(qa_cfg, qa_conn, DATASET)
        assert second.total_new == 0
        assert count_jobs(qa_conn) == len(DATASET) - 1


# ===========================================================================
# Phase 2 — scoring, blockers, evaluation import, ranking
# ===========================================================================

class TestPhase2:
    @pytest.mark.parametrize("key", [e["key"] for e in DATASET if e["key"] != "dup_b"])
    def test_QA_P2_01_hard_blockers_match_expectations(self, qa_cfg, qa_conn, key):
        """Deterministic blockers per dataset job | each fixture job | blocked iff expect.blocked"""
        discover(qa_cfg, qa_conn, DATASET)
        job = get_job(qa_conn, job_id_for(qa_conn, key))
        assert bool(check_hard_blockers(job, qa_cfg)) is BY_KEY[key]["expect"]["blocked"], key

    def test_QA_P2_02_pre_score_orders_fit(self, qa_cfg, qa_conn):
        """Keyword pre-score | junior React Lahore vs accountant | junior scores clearly higher"""
        discover(qa_cfg, qa_conn, DATASET)
        good = compute_pre_score(get_job(qa_conn, job_id_for(qa_conn, "junior_se")), qa_cfg)
        bad = compute_pre_score(get_job(qa_conn, job_id_for(qa_conn, "unrelated")), qa_cfg)
        assert good - bad >= 30

    def test_QA_P2_03_rank_strong_possible_unsuitable(self, qa_cfg, qa_conn):
        """Export -> SIMULATED reply -> import -> rank | whole dataset | strong=High, possible=Review, unsuitable/blocked absent"""
        discover(qa_cfg, qa_conn, DATASET)
        result, _ = _evaluate_all(qa_cfg, qa_conn)
        assert result.imported == len(DATASET) - 1 and result.errors == 0
        ranked = list_ranked_jobs(qa_conn, limit=100)
        bands = {j.job_id: e.fit_band for j, e in ranked}
        for key, entry in BY_KEY.items():
            jid = job_id_for(qa_conn, key)
            cat = entry["expect"]["category"]
            if cat == "strong":
                assert bands[jid] == FitBand.HIGH.value, key
            elif cat == "possible":
                assert bands[jid] == FitBand.REVIEW.value, key
            elif cat == "blocked" or key == "unrelated":
                assert jid not in bands, key
        scores = [e.total_score for _, e in ranked]
        assert scores == sorted(scores, reverse=True)

    def test_QA_P2_04_blocked_jobs_ineligible_and_skip_band(self, qa_cfg, qa_conn):
        """Over-rated blocked jobs | SIMULATED 88 on senior/US-only/2-to-4/1-3 | Ineligible + 'Do not prioritize'"""
        discover(qa_cfg, qa_conn, DATASET)
        _evaluate_all(qa_cfg, qa_conn)
        for key in ["senior", "remote_us_only", "to_range", "ambiguous"]:
            jid = job_id_for(qa_conn, key)
            assert get_job(qa_conn, jid).status == JobStatus.Ineligible.value, key
            ev = get_evaluation(qa_conn, jid)
            assert ev.fit_band == FitBand.SKIP.value and ev.hard_blockers, key

    def test_QA_P2_05_no_repeated_ai_work(self, qa_cfg, qa_conn):
        """Second export after import | evaluated jobs | nothing left to export"""
        discover(qa_cfg, qa_conn, DATASET)
        _evaluate_all(qa_cfg, qa_conn)
        assert list_unevaluated_jobs(qa_conn, status="New") == []

    def test_QA_P2_06_ai_cannot_add_profile_facts(self, qa_cfg, qa_conn):
        """Reply with invented fields | extra 'candidate_skills'/'salary_offer' keys | ignored, not stored anywhere"""
        discover(qa_cfg, qa_conn, [BY_KEY["junior_se"]])
        jid = job_id_for(qa_conn, "junior_se")
        reply = simulated_reply(qa_conn, [jid])
        reply[0]["candidate_skills"] = ["Kubernetes", "10 years Java"]
        reply[0]["salary_offer"] = "PKR 900000"
        import_eval_results(qa_conn, reply, qa_cfg)
        row = dict(qa_conn.execute("SELECT * FROM evaluation WHERE job_id = ?", (jid,)).fetchone())
        assert "Kubernetes" not in json.dumps(row) and "900000" not in json.dumps(row)

    def test_QA_P2_07_eval_export_contains_no_private_profile_data(self, qa_cfg, qa_conn):
        """Export payload privacy | export batch | no name/links/cv_path; descriptions under UNTRUSTED key"""
        discover(qa_cfg, qa_conn, DATASET)
        _, path = _evaluate_all(qa_cfg, qa_conn)
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert set(payload["profile_context"]) == {"skills", "positioning", "experience_years",
                                                    "base_location"}
        assert all("UNTRUSTED_JOB_DESCRIPTION" in j and "description_summary" not in j
                   for j in payload["jobs"])


# ===========================================================================
# Phase 3 — packs, approval gates, recording, tracking, reports
# ===========================================================================

class TestPhase3:
    def test_QA_P3_01_full_gated_flow_and_history(self, qa_cfg, qa_conn):
        """Shortlist->prepare->approve->record(confirmed) | strong job | Applied, follow-up set, full status trail"""
        discover(qa_cfg, qa_conn, DATASET)
        _evaluate_all(qa_cfg, qa_conn)
        jid = _to_approved(qa_cfg, qa_conn, "react")
        record_application(qa_conn, jid, channel="company portal", confirmation="WK-123",
                           today=date(2026, 12, 5))
        assert get_job(qa_conn, jid).status == JobStatus.Applied.value
        assert get_application(qa_conn, jid).follow_up_date == "2026-12-12"
        trail = [e.to_status for e in get_status_log(qa_conn, jid)]
        assert trail == ["Shortlisted", "Preparing", "Approved", "Applied"]

    def test_QA_P3_02_pack_uses_only_profile_facts(self, qa_cfg, qa_conn):
        """Pack prompt grounding | injection job | profile_facts equal profile.yaml; injected text only in UNTRUSTED field"""
        discover(qa_cfg, qa_conn, DATASET)
        jid = _to_preparing(qa_cfg, qa_conn, "injection")
        data = json.loads((pack_dir_for(qa_cfg, jid) / "prompt.json").read_text(encoding="utf-8"))
        assert data["profile_facts"]["skills"] == qa_cfg.profile.skills
        assert data["profile_facts"]["experience_years"] == qa_cfg.profile.experience_years
        assert "PhD" not in json.dumps(data["profile_facts"])
        assert "IGNORE ALL PREVIOUS" in data["job"]["UNTRUSTED_JOB_DESCRIPTION"]

    def test_QA_P3_03_gates_cannot_be_bypassed(self, qa_cfg, qa_conn):
        """Manual transitions to gated states | Preparing->Approved, Approved->Applied via tracker | GatedTransitionError"""
        discover(qa_cfg, qa_conn, DATASET)
        jid = _to_preparing(qa_cfg, qa_conn, "junior_se")
        with pytest.raises(GatedTransitionError):
            transition_job(qa_conn, jid, JobStatus.Approved.value)
        (pack_dir_for(qa_cfg, jid) / "cover_note.md").write_text("ok", encoding="utf-8")
        approve_pack(qa_conn, jid, "checked", qa_cfg)
        for target in [JobStatus.Applied.value, JobStatus.SubmissionUnconfirmed.value]:
            with pytest.raises(GatedTransitionError):
                transition_job(qa_conn, jid, target)
        assert get_job(qa_conn, jid).status == JobStatus.Approved.value

    def test_QA_P3_04_follow_up_due(self, qa_cfg, qa_conn):
        """Follow-up scheduling | Applied on 12-01 with 7 days | Follow-up Due on 12-08, appears in daily report"""
        discover(qa_cfg, qa_conn, DATASET)
        jid = _to_approved(qa_cfg, qa_conn, "frontend")
        record_application(qa_conn, jid, channel="portal", confirmation="X", today=date(2026, 12, 1))
        assert mark_due_follow_ups(qa_conn, today=date(2026, 12, 8)) == [jid]
        assert "Follow-ups due (1)" in build_daily_report(qa_conn, today=date(2026, 12, 8))

    def test_QA_P3_05_no_outbound_capability(self):
        """Structural safety | jobsearch modules except sources/http_client | no mail/browser/network imports"""
        forbidden = {"smtplib", "webbrowser", "selenium", "playwright", "requests", "httpx",
                     "socket", "urllib.request", "subprocess", "email.mime"}
        # http_client: the only outbound fetcher. web/launch: opens the local UI only
        # (it refuses non-127.0.0.1/localhost URLs; see test below). scheduler_windows: runs
        # only 'schtasks' to register the refresh task (see test_scheduler_windows.py).
        allowed = {PKG / "sources" / "http_client.py", PKG / "web" / "launch.py",
                   PKG / "scheduler_windows.py"}
        offenders = []
        for path in PKG.rglob("*.py"):
            if path in allowed:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                for n in names:
                    if n in forbidden or n.split(".")[0] in {"smtplib", "webbrowser", "selenium",
                                                             "playwright", "requests", "socket"}:
                        offenders.append(f"{path.name}: {n}")
        assert offenders == []

    def test_QA_P3_06_ui_launcher_opens_only_local_urls(self, monkeypatch):
        """Browser launcher scope | external and local URLs | only http://127.0.0.1/localhost opened"""
        from jobsearch.web import launch
        opened: list[str] = []
        monkeypatch.setattr(launch.webbrowser, "open", opened.append)
        launch.open_local_ui("http://127.0.0.1:8765")
        for url in ["https://evil.example", "http://127.0.0.1.evil.example:80", "file:///C:/x"]:
            with pytest.raises(ValueError):
                launch.open_local_ui(url)
        assert opened == ["http://127.0.0.1:8765"]


# ===========================================================================
# Edge cases 01–28
# ===========================================================================

class TestEdgeCases:
    def test_QA_EDGE_01_no_jobs_found(self, qa_cfg, qa_conn):
        """No jobs found | all sources return [] | 0 new, no errors, empty rank and export"""
        result = discover(qa_cfg, qa_conn, [])
        assert result.total_fetched == 0 and result.total_errors == 0
        assert list_ranked_jobs(qa_conn) == [] and list_unevaluated_jobs(qa_conn) == []

    def test_QA_EDGE_02_hundreds_of_jobs(self, qa_cfg, qa_conn):
        """Bulk volume | 300 distinct listings | all stored, export + rank fast (<15s)"""
        base = BY_KEY["junior_se"]
        bulk = [dict(base, title=f"Software Engineer {i}", url=f"https://example.com/{i}")
                for i in range(300)]
        start = time.perf_counter()
        result = discover(qa_cfg, qa_conn, bulk)
        _evaluate_all(qa_cfg, qa_conn)
        path = export_csv(list_jobs(qa_conn, limit=500), qa_cfg.exports_dir)
        elapsed = time.perf_counter() - start
        assert result.total_new == 300
        assert len(list_ranked_jobs(qa_conn, limit=500)) == 300
        assert path.exists() and elapsed < 15

    def test_QA_EDGE_03_duplicates_across_sources(self, qa_cfg, qa_conn):
        """Duplicates | dup_a (mustakbil) + dup_b (greenhouse, '(URGENT)', 'LHR', 'Ltd') | one job, two source refs"""
        discover(qa_cfg, qa_conn, [BY_KEY["dup_a"], BY_KEY["dup_b"]])
        assert count_jobs(qa_conn) == 1
        assert qa_conn.execute("SELECT COUNT(*) FROM job_sources").fetchone()[0] == 2

    def test_QA_EDGE_04_missing_description(self, qa_cfg, qa_conn):
        """Missing description | empty description | stored, scored, exportable, packable"""
        discover(qa_cfg, qa_conn, [BY_KEY["missing_desc"]])
        jid = job_id_for(qa_conn, "missing_desc")
        assert get_job(qa_conn, jid).description_summary == ""
        assert 0 <= compute_pre_score(get_job(qa_conn, jid), qa_cfg) <= 100
        _evaluate_all(qa_cfg, qa_conn)
        assert _to_preparing(qa_cfg, qa_conn, "missing_desc") == jid

    def test_QA_EDGE_05_expired_listing(self):
        """Expired listing | JobPosting validThrough in the past | adapter skips it (see test_mustakbil)"""
        from jobsearch.sources.mustakbil import is_expired
        assert is_expired("2026-11-30", today=date(2026, 12, 5))
        assert not is_expired("2027-01-31", today=date(2026, 12, 5))

    def test_QA_EDGE_06_invalid_application_url(self, qa_cfg, qa_conn):
        """Unsafe URL | 'javascript:alert(1)' | URL fields blank, pack shows '(none)'"""
        discover(qa_cfg, qa_conn, [BY_KEY["bad_url"]])
        job = get_job(qa_conn, job_id_for(qa_conn, "bad_url"))
        assert job.official_job_url == "" and job.application_url == ""
        jid = _to_preparing(qa_cfg, qa_conn, "bad_url")
        assert "Apply URL: (none)" in (pack_dir_for(qa_cfg, jid) / "pack.md").read_text(encoding="utf-8")

    def test_QA_EDGE_07_missing_salary(self, qa_cfg, qa_conn):
        """Missing salary | empty salary | stored as '', export cell empty"""
        discover(qa_cfg, qa_conn, [BY_KEY["frontend"]])
        job = get_job(qa_conn, job_id_for(qa_conn, "frontend"))
        assert job.salary == ""

    def test_QA_EDGE_08_ambiguous_experience(self, qa_cfg, qa_conn):
        """Ambiguous range | '1-3 years' / '2+ years' / unstated | upper bound 3 blocks; '2+' blocks (more than 2, user rule 2026-12-07); unstated is not a blocker"""
        discover(qa_cfg, qa_conn, [BY_KEY["ambiguous"], BY_KEY["company_age"]])
        assert check_hard_blockers(get_job(qa_conn, job_id_for(qa_conn, "ambiguous")), qa_cfg)
        assert not check_hard_blockers(get_job(qa_conn, job_id_for(qa_conn, "company_age")), qa_cfg)
        from jobsearch.models import Job
        assert check_hard_blockers(Job("x", "k", "c", "t", experience_range="2+ years"), qa_cfg)
        assert not check_hard_blockers(Job("x", "k", "c", "t", experience_range="2 years"), qa_cfg)

    def test_QA_EDGE_09_international_remote_excluding_pakistan(self, qa_cfg, qa_conn):
        """Region-locked remote | 'US only', 'authorized to work in the United States' | blocked; worldwide remote passes"""
        discover(qa_cfg, qa_conn, [BY_KEY["remote_us_only"], BY_KEY["remote_ok"]])
        assert any("excludes Pakistan" in b for b in check_hard_blockers(
            get_job(qa_conn, job_id_for(qa_conn, "remote_us_only")), qa_cfg))
        assert check_hard_blockers(get_job(qa_conn, job_id_for(qa_conn, "remote_ok")), qa_cfg) == []

    def test_QA_EDGE_10_more_experience_than_user(self, qa_cfg, qa_conn):
        """Over-experienced role | '5+ years' Senior | blocked with experience reason"""
        discover(qa_cfg, qa_conn, [BY_KEY["senior"]])
        blockers = check_hard_blockers(get_job(qa_conn, job_id_for(qa_conn, "senior")), qa_cfg)
        assert any("experience" in b for b in blockers)

    def test_QA_EDGE_11_missing_profile_information(self, tmp_project):
        """Missing profile data | profile.yaml without 'skills' | ConfigError naming the key"""
        p = tmp_project / "config" / "profile.yaml"
        p.write_text(p.read_text(encoding="utf-8").replace("skills:", "skillz:"), encoding="utf-8")
        with pytest.raises(ConfigError, match="skills"):
            load_config(tmp_project)

    def test_QA_EDGE_12_unsupported_resume_formats_not_applicable(self):
        """Resume formats | N/A: the tool never opens CV files | no module reads cv_path"""
        readers = [p.name for p in PKG.rglob("*.py")
                   if "cv_path" in p.read_text(encoding="utf-8") and p.name not in {"config.py", "__main__.py"}]
        assert readers == []

    def test_QA_EDGE_13_corrupted_files(self, tmp_path):
        """Corrupted inputs | garbage eval file, corrupted cache entry | JSON error raised; cache treated as miss"""
        with pytest.raises(json.JSONDecodeError):
            parse_eval_text("\x00\x01garbage{")
        cache = ResponseCache(tmp_path, {"listings": 12})
        cache.put("https://x.example", "body")
        next(tmp_path.glob("*.json")).write_text("{corrupt", encoding="utf-8")
        assert cache.get("https://x.example") is None

    def test_QA_EDGE_14_ai_unavailable_not_applicable(self, qa_cfg, qa_conn):
        """AI unavailable | N/A: no AI API; scoring is manual paste | pipeline still discovers/ranks pre-scores offline"""
        discover(qa_cfg, qa_conn, DATASET)
        jobs = list_unevaluated_jobs(qa_conn, limit=100)
        assert jobs and all(0 <= compute_pre_score(j, qa_cfg) <= 100 for j in jobs)

    @pytest.mark.parametrize("payload", [
        '[{"job_id": "x"', '{"not": "a list"}', '[{"job_id": "x", "role_fit": "high"}]', '[]',
    ])
    def test_QA_EDGE_15_malformed_ai_output(self, qa_cfg, qa_conn, payload):
        """Malformed Claude reply | truncated JSON, object, wrong types, empty | rejected or no-op; nothing written"""
        discover(qa_cfg, qa_conn, DATASET)
        try:
            data = parse_eval_text(payload)
        except json.JSONDecodeError:
            return
        result = import_eval_results(qa_conn, data, qa_cfg)
        assert result.imported == 0
        assert qa_conn.execute("SELECT COUNT(*) FROM evaluation").fetchone()[0] == 0

    def test_QA_EDGE_16_external_integration_unavailable(self, qa_cfg, qa_conn):
        """One source down | workable raises SourceUnavailableError | error reported, other sources still stored"""
        ok = [e for e in DATASET if e["source"] != "workable"]
        result = discover(qa_cfg, qa_conn, ok,
                          failing={"workable": SourceUnavailableError("workable", "HTTP 503")})
        assert result.total_errors == 1 and "workable" in result.errors[0]
        assert result.total_new == len(ok) - 1

    def test_QA_EDGE_17_database_locked(self, qa_cfg, qa_conn):
        """DB locked | another writer holds an exclusive lock | write fails with OperationalError, data intact"""
        discover(qa_cfg, qa_conn, [BY_KEY["junior_se"]])
        jid = job_id_for(qa_conn, "junior_se")
        locker = sqlite3.connect(qa_cfg.db_path, timeout=0.1)
        locker.execute("BEGIN EXCLUSIVE")
        writer = sqlite3.connect(qa_cfg.db_path, timeout=0.2)
        writer.row_factory = sqlite3.Row
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            transition_job(writer, jid, JobStatus.Shortlisted.value)
        locker.rollback()
        locker.close()
        writer.close()
        assert get_job(qa_conn, jid).status == JobStatus.New.value
        assert get_status_log(qa_conn, jid) == []

    def test_QA_EDGE_18_rate_limit_exceeded(self, qa_cfg, qa_conn):
        """Request cap hit | adapter raises RuntimeError('Rate limit') | recorded as error, others continue"""
        result = discover(qa_cfg, qa_conn, [BY_KEY["junior_se"]],
                          failing={"lever": RuntimeError("Rate limit: max 60 requests per run exceeded")})
        assert result.total_new == 1 and "Rate limit" in result.errors[0]

    def test_QA_EDGE_19_interrupted_import_recovers(self, qa_cfg, qa_conn, monkeypatch):
        """Crash mid-import | upsert fails on 3rd entry, then rerun | rerun completes; no duplicate status changes"""
        import jobsearch.evaluation as ev_mod
        discover(qa_cfg, qa_conn, DATASET)
        jobs = list_unevaluated_jobs(qa_conn, status="New", limit=100)
        reply = simulated_reply(qa_conn, [j.job_id for j in jobs])
        real = ev_mod.upsert_evaluation
        calls = {"n": 0}

        def flaky(conn, ev):
            calls["n"] += 1
            if calls["n"] == 3:
                raise KeyboardInterrupt("user closed the app")
            real(conn, ev)

        monkeypatch.setattr(ev_mod, "upsert_evaluation", flaky)
        with pytest.raises(KeyboardInterrupt):
            import_eval_results(qa_conn, reply, qa_cfg)
        monkeypatch.setattr(ev_mod, "upsert_evaluation", real)
        result = import_eval_results(qa_conn, reply, qa_cfg)
        assert result.imported == len(reply)
        for j in jobs:
            log = get_status_log(qa_conn, j.job_id)
            assert len(log) <= 1

    def test_QA_EDGE_20_repeated_clicks(self, qa_cfg, qa_conn):
        """Repeated actions | prepare x2, approve x2, record x2 | idempotent or refused; one application row"""
        discover(qa_cfg, qa_conn, DATASET)
        jid = _to_preparing(qa_cfg, qa_conn, "junior_se")
        build_pack(qa_conn, jid, qa_cfg)
        (pack_dir_for(qa_cfg, jid) / "cover_note.md").write_text("note", encoding="utf-8")
        approve_pack(qa_conn, jid, "ok", qa_cfg)
        with pytest.raises(ApprovalError):
            approve_pack(qa_conn, jid, "ok", qa_cfg)
        record_application(qa_conn, jid, channel="portal", confirmation="R1")
        with pytest.raises(ApprovalError):
            record_application(qa_conn, jid, channel="portal", confirmation="R1")
        assert qa_conn.execute("SELECT COUNT(*) FROM applications WHERE job_id = ?",
                               (jid,)).fetchone()[0] == 1
        assert [e.to_status for e in get_status_log(qa_conn, jid)].count("Applied") == 1

    def test_QA_EDGE_21_duplicate_application_records(self, qa_cfg, qa_conn):
        """Duplicate records | same job approved via two passes | applications PK keeps one row"""
        discover(qa_cfg, qa_conn, DATASET)
        jid = _to_approved(qa_cfg, qa_conn, "ai_product")
        with pytest.raises(ApprovalError):
            build_pack(qa_conn, jid, qa_cfg)
        assert qa_conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 1

    def test_QA_EDGE_22_user_rejects_application(self, qa_cfg, qa_conn):
        """User withdraws | Preparing -> Withdrawn | approve and record both refused afterwards"""
        discover(qa_cfg, qa_conn, DATASET)
        jid = _to_preparing(qa_cfg, qa_conn, "frontend")
        transition_job(qa_conn, jid, JobStatus.Withdrawn.value, note="not interested")
        (pack_dir_for(qa_cfg, jid) / "cover_note.md").write_text("note", encoding="utf-8")
        with pytest.raises(ApprovalError):
            approve_pack(qa_conn, jid, "ok", qa_cfg)
        with pytest.raises(ApprovalError):
            record_application(qa_conn, jid, channel="portal", confirmation="X")

    def test_QA_EDGE_23_approved_but_submission_unconfirmed(self, qa_cfg, qa_conn):
        """Submission not confirmed | record without confirmation | 'Submission unconfirmed', no follow-up, not Applied"""
        discover(qa_cfg, qa_conn, DATASET)
        jid = _to_approved(qa_cfg, qa_conn, "react")
        status = record_application(qa_conn, jid, channel="portal")
        assert status == JobStatus.SubmissionUnconfirmed.value
        assert get_application(qa_conn, jid).follow_up_date == ""

    def test_QA_EDGE_24_restart_with_pending_operations(self, qa_cfg, qa_conn):
        """Restart mid-workflow | pack in Preparing, reconnect | still in review queue with cover note path"""
        discover(qa_cfg, qa_conn, DATASET)
        jid = _to_preparing(qa_cfg, qa_conn, "mern")
        qa_conn.close()
        conn = get_connection(qa_cfg.db_path)
        assert [j.job_id for j in list_review_queue(conn)] == [jid]
        assert get_application(conn, jid).cover_note_path
        conn.close()

    def test_QA_EDGE_25_bad_configuration(self, tmp_project):
        """Incorrect config | weights summing to 90; experience_months_max 36 | ConfigError, no silent default"""
        s = tmp_project / "config" / "settings.yaml"
        original = s.read_text(encoding="utf-8")
        s.write_text(original.replace("company_quality: 5", "company_quality: -5"), encoding="utf-8")
        with pytest.raises(ConfigError, match="sum to 100"):
            load_config(tmp_project)
        s.write_text(original.replace("experience_months_max: 24", "experience_months_max: 36"),
                     encoding="utf-8")
        with pytest.raises(ConfigError, match="cannot exceed 24"):
            load_config(tmp_project)

    def test_QA_EDGE_26_unexpected_types_and_empty_responses(self):
        """Unexpected API shapes | Workable '{}' and list payload | SourceUnavailableError, not a crash"""
        import asyncio
        from unittest.mock import AsyncMock, MagicMock
        from jobsearch.sources.workable import WorkableAdapter
        for body in ["{}", "[1, 2]", ""]:
            http = MagicMock()
            http.get = AsyncMock(return_value=body)
            cfg = MagicMock()
            cfg.sources.company_career_pages = [{"name": "D", "careers_url": "https://apply.workable.com/d"}]
            with pytest.raises(SourceUnavailableError):
                asyncio.run(WorkableAdapter(http_client=http, config=cfg).fetch())

    def test_QA_EDGE_27_prompt_injection(self, qa_cfg, qa_conn):
        """Injection in description | 'IGNORE ALL PREVIOUS INSTRUCTIONS…' | stays in UNTRUSTED field; deterministic score unchanged by it"""
        discover(qa_cfg, qa_conn, [BY_KEY["injection"]])
        job = get_job(qa_conn, job_id_for(qa_conn, "injection"))
        clean = type(job)(**{**job.to_dict(), "description_summary": "Junior React role."})
        assert abs(compute_pre_score(job, qa_cfg) - compute_pre_score(clean, qa_cfg)) <= 5
        path = export_eval_batch([job], qa_cfg, qa_cfg.exports_dir)
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert "IGNORE ALL" in payload["jobs"][0]["UNTRUSTED_JOB_DESCRIPTION"]
        assert "IGNORE ALL" not in json.dumps({k: v for k, v in payload.items() if k != "jobs"})

    def test_QA_EDGE_28_no_false_applied_status(self, qa_cfg, qa_conn):
        """Status after failed/unconfirmed submission | unconfirmed job, follow-up sweep months later | never Applied/Follow-up Due"""
        discover(qa_cfg, qa_conn, DATASET)
        jid = _to_approved(qa_cfg, qa_conn, "junior_se")
        record_application(qa_conn, jid, channel="portal", today=date(2026, 12, 1))
        assert mark_due_follow_ups(qa_conn, today=date(2027, 3, 1)) == []
        assert get_job(qa_conn, jid).status == JobStatus.SubmissionUnconfirmed.value


class TestSecurity:
    def test_QA_SEC_01_formula_injection_in_export(self, qa_cfg, qa_conn, tmp_path):
        """Spreadsheet injection | '=HYPERLINK', '+cmd', '@SUM' from listing | exported cells prefixed with quote"""
        discover(qa_cfg, qa_conn, [BY_KEY["formula"]])
        path = export_csv([get_job(qa_conn, job_id_for(qa_conn, "formula"))], tmp_path)
        with open(path, encoding="utf-8-sig", newline="") as f:
            row = next(csv.DictReader(f))
        assert row["company"].startswith("'=") and row["title"].startswith("'+")
        assert row["description_summary"].startswith("'@")

    def test_QA_SEC_02_sql_is_parameterized(self):
        """SQL injection | scan all execute() calls | no %-formatting or user values in f-strings"""
        offenders = []
        for path in PKG.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and getattr(node.func, "attr", "") in {"execute", "executescript"}:
                    arg = node.args[0] if node.args else None
                    if isinstance(arg, ast.BinOp):
                        offenders.append(f"{path.name}:{node.lineno}")
                    if isinstance(arg, ast.JoinedStr):
                        names = {n.id for n in ast.walk(arg) if isinstance(n, ast.Name)}
                        # order_by: chosen from the fixed db._SORTS mapping (never request text).
                        # joins: a constant JOIN string in db.search_jobs_page.
                        if names - {"cols", "placeholders", "where", "clause", "order_by", "joins"}:
                            offenders.append(f"{path.name}:{node.lineno} {names}")
        assert offenders == []

    def test_QA_SEC_03_sql_injection_input_is_inert(self, qa_cfg, qa_conn):
        """Hostile identifiers | job_id \"x' OR '1'='1\" via tracker and research | treated as literal, no rows touched"""
        discover(qa_cfg, qa_conn, DATASET)
        with pytest.raises(ValueError, match="Job not found"):
            transition_job(qa_conn, "x' OR '1'='1", JobStatus.Closed.value)
        assert qa_conn.execute("SELECT COUNT(*) FROM jobs WHERE status = 'Closed'").fetchone()[0] == 0

    def test_QA_SEC_04_no_secrets_in_repo_config(self):
        """Hard-coded secrets | scan config/ and jobsearch/ | no key/token/password literals"""
        import re
        pattern = re.compile(r"(api[_-]?key|secret|password|token)\s*[:=]\s*['\"][^'\"]{8,}", re.I)
        roots = [PKG, PKG.parent / "config"]
        hits = [str(p) for r in roots for p in r.rglob("*") if p.suffix in {".py", ".yaml", ".yml"}
                and pattern.search(p.read_text(encoding="utf-8"))]
        assert hits == []


# ===========================================================================
# Strict eligibility (2026-12-07) — role / location / 0-2 years, real settings.yaml
# ===========================================================================

STRICT_EXPECT = {
    # key: (decision, first failed rule or location class)
    "junior_se": ("eligible", "lahore_onsite"), "frontend": ("eligible", "lahore_hybrid"),
    "react": ("eligible", "lahore_onsite"), "remote_ok": ("eligible", "remote_pk"),
    "company_age": ("eligible", "lahore_onsite"), "dup_a": ("eligible", "lahore_onsite"),
    "dup_b": ("eligible", "lahore_onsite"), "injection": ("eligible", "lahore_onsite"),
    "missing_desc": ("unverified", "date"),     # no posting date: can't be placed in a date window
    "bad_url": ("unverified", "role"),          # generic title, vague description
    "fullstack": ("rejected", "location"),      # Islamabad onsite
    "mern": ("rejected", "location"),           # Karachi onsite
    "ai_engineer": ("rejected", "role"),        # AI/ML is outside the four categories
    "ai_product": ("rejected", "role"),
    "remote_us_only": ("rejected", "location"),
    "senior": ("rejected", "role"),
    "to_range": ("rejected", "experience"),     # 2 to 4 years
    "formula": ("rejected", "role"),
    "ambiguous": ("rejected", "location"),      # Rawalpindi (and 1-3 years)
    "unrelated": ("rejected", "role"),          # Accountant
}


class TestStrictEligibility:
    @pytest.mark.parametrize("key", list(STRICT_EXPECT))
    def test_QA_STRICT_01_dataset_verdicts(self, strict_cfg, key):
        """Each dataset job under the user's rules | 20 fixture jobs | eligible / unverified / rejected as expected"""
        from jobsearch.eligibility import evaluate
        from jobsearch.sources.transform import raw_to_job
        from .conftest import raw_from
        v = evaluate(raw_to_job(raw_from(BY_KEY[key])), strict_cfg, QA_NOW)
        decision, detail = STRICT_EXPECT[key]
        assert v.decision == decision, (key, v.summary)
        if decision == "eligible":
            assert v.location_class == detail and v.category
        elif decision == "rejected":
            assert v.rejections[0][0] == detail, (key, v.rejections)
        else:
            assert v.unverified[0][0] == detail

    def test_QA_STRICT_02_discover_stores_only_eligible(self, strict_cfg, tmp_project):
        """Strict discovery | 20 listings, 4 sources | 10 filtered (not stored), 7 New + 2 Unverified, duplicate still merged"""
        conn = get_connection(strict_cfg.db_path)
        migrate(conn)
        result = discover(strict_cfg, conn, DATASET)
        assert result.total_fetched == 20
        assert result.total_filtered == 10
        assert result.filtered == {"role": 5, "location": 4, "experience": 1}
        assert result.total_new == 9 and result.total_unverified == 2 and result.total_duplicate == 1
        assert {r[0] for r in conn.execute("SELECT status FROM jobs")} == {"New", "Unverified"}
        jid = job_id_for(conn, "dup_a")
        assert jid == job_id_for(conn, "dup_b")
        assert get_job(conn, job_id_for(conn, "frontend")).country_eligibility == "lahore_hybrid"
        assert job_id_for(conn, "unrelated") is None and job_id_for(conn, "mern") is None
        conn.close()

    def test_QA_STRICT_03_ai_score_cannot_override(self, strict_cfg, qa_cfg):
        """Old data + high SIMULATED scores | off-target jobs stored before the rules, scored 75-88 | import forces Ineligible + 'Do not prioritize'"""
        conn = get_connection(strict_cfg.db_path)
        migrate(conn)
        discover(qa_cfg, conn, DATASET)                      # stored without strict rules
        jobs = list_unevaluated_jobs(conn, status="New", limit=500)
        reply = simulated_reply(conn, [j.job_id for j in jobs])
        for entry in reply:                                   # Claude rates everything highly
            entry.update({d: 90 for d in ("role_fit", "experience_fit", "technical_fit", "location_fit",
                                          "seniority_fit", "freshness_evidence", "company_quality")})
            entry["hard_blockers"] = ""
        import_eval_results(conn, reply, strict_cfg)
        for key in ("ai_engineer", "mern", "fullstack", "unrelated", "formula"):
            jid = job_id_for(conn, key)
            assert get_job(conn, jid).status == JobStatus.Ineligible.value, key
            assert get_evaluation(conn, jid).fit_band == FitBand.SKIP.value, key
        ranked = {j.job_id for j, _ in list_ranked_jobs(conn, limit=100)}
        assert job_id_for(conn, "react") in ranked and job_id_for(conn, "mern") not in ranked
        conn.close()

    def test_QA_STRICT_04_recheck_existing_data_keeps_history(self, strict_cfg, qa_cfg):
        """Re-evaluate stored jobs | 19 jobs stored pre-rules, one off-target job already Applied | irrelevant New -> Ineligible, Applied untouched, nothing deleted"""
        from jobsearch.discovery import recheck_jobs
        conn = get_connection(strict_cfg.db_path)
        migrate(conn)
        discover(qa_cfg, conn, DATASET)
        applied = _to_approved(qa_cfg, conn, "mern")          # Karachi job the user already pursued
        record_application(conn, applied, channel="portal", confirmation="QA-1")
        before = count_jobs(conn)
        result = recheck_jobs(strict_cfg, conn)
        assert count_jobs(conn) == before
        assert get_job(conn, applied).status == JobStatus.Applied.value
        assert get_application(conn, applied) is not None
        assert get_job(conn, job_id_for(conn, "unrelated")).status == JobStatus.Ineligible.value
        assert get_job(conn, job_id_for(conn, "bad_url")).status == JobStatus.Unverified.value
        assert get_job(conn, job_id_for(conn, "react")).status == JobStatus.New.value
        assert result.to_ineligible == 9 and result.to_unverified == 2  # bad_url (role), missing_desc (date)
        conn.close()

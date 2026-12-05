"""Tests for evaluation DB helpers: upsert, get, list, ranked join."""

from __future__ import annotations

import sqlite3

import pytest

from jobsearch.db import (
    get_evaluation,
    get_job_id_by_dedup_key,
    insert_job,
    list_evaluations,
    list_ranked_jobs,
    list_unevaluated_jobs,
    upsert_evaluation,
)
from jobsearch.models import Evaluation, FitBand, Job


def _make_job(job_id: str = "j1", dedup_key: str = "acme|dev|lahore", **kw) -> Job:
    defaults = {
        "job_id": job_id,
        "dedup_key": dedup_key,
        "company": "Acme",
        "title": "Dev",
        "location": "Lahore",
        "status": "New",
    }
    defaults.update(kw)
    return Job(**defaults)


def _make_eval(job_id: str = "j1", total_score: float = 75.0, **kw) -> Evaluation:
    defaults = {
        "job_id": job_id,
        "role_fit": 80.0,
        "experience_fit": 90.0,
        "technical_fit": 70.0,
        "location_fit": 85.0,
        "seniority_fit": 95.0,
        "freshness_evidence": 60.0,
        "company_quality": 50.0,
        "total_score": total_score,
        "pre_score": 65.0,
        "fit_band": FitBand.REVIEW.value,
        "hard_blockers": "",
        "missing_requirements": "AWS",
        "rationale": "Good fit",
        "next_action": "Apply",
        "evaluated_at": "2026-12-04T00:00:00+00:00",
    }
    defaults.update(kw)
    return Evaluation(**defaults)


# ---------------------------------------------------------------------------
# upsert + get
# ---------------------------------------------------------------------------

class TestUpsertGetEvaluation:
    def test_upsert_and_get_roundtrip(self, tmp_db):
        insert_job(tmp_db, _make_job())
        ev = _make_eval()
        upsert_evaluation(tmp_db, ev)
        got = get_evaluation(tmp_db, "j1")
        assert got is not None
        assert got.job_id == "j1"
        assert got.total_score == 75.0
        assert got.role_fit == 80.0

    def test_get_nonexistent_returns_none(self, tmp_db):
        assert get_evaluation(tmp_db, "nope") is None

    def test_overwrite_on_re_upsert(self, tmp_db):
        insert_job(tmp_db, _make_job())
        upsert_evaluation(tmp_db, _make_eval(total_score=70.0))
        upsert_evaluation(tmp_db, _make_eval(total_score=90.0))
        got = get_evaluation(tmp_db, "j1")
        assert got.total_score == 90.0

    def test_all_fields_persisted(self, tmp_db):
        insert_job(tmp_db, _make_job())
        ev = _make_eval(
            hard_blockers="experience >2yr",
            missing_requirements="AWS, Docker",
            rationale="Strong React match",
            next_action="Apply — good fit",
        )
        upsert_evaluation(tmp_db, ev)
        got = get_evaluation(tmp_db, "j1")
        assert got.hard_blockers == "experience >2yr"
        assert got.missing_requirements == "AWS, Docker"
        assert got.rationale == "Strong React match"
        assert got.next_action == "Apply — good fit"
        assert got.evaluated_at == "2026-12-04T00:00:00+00:00"

    def test_fk_constraint(self, tmp_db):
        with pytest.raises(sqlite3.IntegrityError):
            upsert_evaluation(tmp_db, _make_eval(job_id="nonexistent"))


# ---------------------------------------------------------------------------
# list_evaluations
# ---------------------------------------------------------------------------

class TestListEvaluations:
    def test_empty(self, tmp_db):
        assert list_evaluations(tmp_db) == []

    def test_all_ordered_by_score(self, tmp_db):
        for i, score in enumerate([60, 90, 75]):
            jid = f"j{i}"
            insert_job(tmp_db, _make_job(job_id=jid, dedup_key=f"k{i}"))
            upsert_evaluation(tmp_db, _make_eval(job_id=jid, total_score=score))
        evals = list_evaluations(tmp_db)
        assert len(evals) == 3
        assert evals[0].total_score == 90
        assert evals[1].total_score == 75
        assert evals[2].total_score == 60

    def test_filter_by_band(self, tmp_db):
        insert_job(tmp_db, _make_job(job_id="j1", dedup_key="k1"))
        insert_job(tmp_db, _make_job(job_id="j2", dedup_key="k2"))
        upsert_evaluation(tmp_db, _make_eval(job_id="j1", fit_band=FitBand.HIGH.value))
        upsert_evaluation(tmp_db, _make_eval(job_id="j2", fit_band=FitBand.SKIP.value))
        evals = list_evaluations(tmp_db, fit_band=FitBand.HIGH.value)
        assert len(evals) == 1
        assert evals[0].job_id == "j1"

    def test_filter_by_min_score(self, tmp_db):
        insert_job(tmp_db, _make_job(job_id="j1", dedup_key="k1"))
        insert_job(tmp_db, _make_job(job_id="j2", dedup_key="k2"))
        upsert_evaluation(tmp_db, _make_eval(job_id="j1", total_score=85))
        upsert_evaluation(tmp_db, _make_eval(job_id="j2", total_score=40))
        evals = list_evaluations(tmp_db, min_score=80)
        assert len(evals) == 1
        assert evals[0].job_id == "j1"

    def test_combined_filters(self, tmp_db):
        insert_job(tmp_db, _make_job(job_id="j1", dedup_key="k1"))
        insert_job(tmp_db, _make_job(job_id="j2", dedup_key="k2"))
        insert_job(tmp_db, _make_job(job_id="j3", dedup_key="k3"))
        upsert_evaluation(tmp_db, _make_eval(
            job_id="j1", total_score=90, fit_band=FitBand.HIGH.value))
        upsert_evaluation(tmp_db, _make_eval(
            job_id="j2", total_score=85, fit_band=FitBand.REVIEW.value))
        upsert_evaluation(tmp_db, _make_eval(
            job_id="j3", total_score=70, fit_band=FitBand.HIGH.value))
        evals = list_evaluations(tmp_db, fit_band=FitBand.HIGH.value, min_score=80)
        assert len(evals) == 1
        assert evals[0].job_id == "j1"

    def test_limit(self, tmp_db):
        for i in range(5):
            jid = f"j{i}"
            insert_job(tmp_db, _make_job(job_id=jid, dedup_key=f"k{i}"))
            upsert_evaluation(tmp_db, _make_eval(job_id=jid, total_score=50 + i * 10))
        evals = list_evaluations(tmp_db, limit=2)
        assert len(evals) == 2


class TestUnevaluatedAndLookup:
    def test_list_unevaluated_excludes_evaluated(self, tmp_db):
        insert_job(tmp_db, _make_job(job_id="j1", dedup_key="k1"))
        insert_job(tmp_db, _make_job(job_id="j2", dedup_key="k2"))
        upsert_evaluation(tmp_db, _make_eval(job_id="j1"))
        assert [j.job_id for j in list_unevaluated_jobs(tmp_db)] == ["j2"]

    def test_list_unevaluated_status_filter(self, tmp_db):
        insert_job(tmp_db, _make_job(job_id="j1", dedup_key="k1", status="New"))
        insert_job(tmp_db, _make_job(job_id="j2", dedup_key="k2", status="Shortlisted"))
        assert [j.job_id for j in list_unevaluated_jobs(tmp_db, status="New")] == ["j1"]

    def test_get_job_id_by_dedup_key(self, tmp_db):
        insert_job(tmp_db, _make_job(job_id="j1", dedup_key="k1"))
        assert get_job_id_by_dedup_key(tmp_db, "k1") == "j1"
        assert get_job_id_by_dedup_key(tmp_db, "missing") is None


# ---------------------------------------------------------------------------
# list_ranked_jobs
# ---------------------------------------------------------------------------

class TestListRankedJobs:
    def test_returns_job_eval_tuples(self, tmp_db):
        insert_job(tmp_db, _make_job())
        upsert_evaluation(tmp_db, _make_eval())
        results = list_ranked_jobs(tmp_db)
        assert len(results) == 1
        job, ev = results[0]
        assert isinstance(job, Job)
        assert isinstance(ev, Evaluation)
        assert job.job_id == "j1"
        assert ev.job_id == "j1"

    def test_ordered_by_score(self, tmp_db):
        for i, score in enumerate([60, 90, 75]):
            jid = f"j{i}"
            insert_job(tmp_db, _make_job(job_id=jid, dedup_key=f"k{i}"))
            upsert_evaluation(tmp_db, _make_eval(job_id=jid, total_score=score))
        results = list_ranked_jobs(tmp_db)
        scores = [ev.total_score for _, ev in results]
        assert scores == [90, 75, 60]

    def test_filter_by_band(self, tmp_db):
        insert_job(tmp_db, _make_job(job_id="j1", dedup_key="k1"))
        insert_job(tmp_db, _make_job(job_id="j2", dedup_key="k2"))
        upsert_evaluation(tmp_db, _make_eval(
            job_id="j1", fit_band=FitBand.HIGH.value, total_score=90))
        upsert_evaluation(tmp_db, _make_eval(
            job_id="j2", fit_band=FitBand.SKIP.value, total_score=30))
        results = list_ranked_jobs(tmp_db, fit_band=FitBand.HIGH.value)
        assert len(results) == 1
        assert results[0][0].job_id == "j1"

    def test_excludes_unevaluated(self, tmp_db):
        insert_job(tmp_db, _make_job(job_id="j1", dedup_key="k1"))
        insert_job(tmp_db, _make_job(job_id="j2", dedup_key="k2"))
        upsert_evaluation(tmp_db, _make_eval(job_id="j1"))
        results = list_ranked_jobs(tmp_db)
        assert len(results) == 1
        assert results[0][0].job_id == "j1"

    def test_limit(self, tmp_db):
        for i in range(5):
            jid = f"j{i}"
            insert_job(tmp_db, _make_job(job_id=jid, dedup_key=f"k{i}"))
            upsert_evaluation(tmp_db, _make_eval(job_id=jid, total_score=50 + i * 10))
        results = list_ranked_jobs(tmp_db, limit=2)
        assert len(results) == 2

    def test_excludes_inactive_by_default(self, tmp_db):
        for i, status in enumerate(["New", "Ineligible", "Closed", "Withdrawn", "Duplicate"]):
            insert_job(tmp_db, _make_job(job_id=f"j{i}", dedup_key=f"k{i}", status=status))
            upsert_evaluation(tmp_db, _make_eval(job_id=f"j{i}", total_score=90 - i))
        assert [j.job_id for j, _ in list_ranked_jobs(tmp_db)] == ["j0"]
        assert len(list_ranked_jobs(tmp_db, include_inactive=True)) == 5

    def test_fields_correct(self, tmp_db):
        insert_job(tmp_db, _make_job(company="TestCorp", title="React Dev"))
        upsert_evaluation(tmp_db, _make_eval(
            rationale="Great match", total_score=88.5))
        results = list_ranked_jobs(tmp_db)
        job, ev = results[0]
        assert job.company == "TestCorp"
        assert job.title == "React Dev"
        assert ev.rationale == "Great match"
        assert ev.total_score == 88.5

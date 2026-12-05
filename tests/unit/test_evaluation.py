"""Tests for evaluation export/import pipeline."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from jobsearch.config import ScoringWeights
from jobsearch.db import get_evaluation, get_job, insert_job, migrate
from jobsearch.evaluation import (
    ImportResult,
    _DIMENSIONS,
    export_eval_batch,
    import_eval_results,
    parse_eval_text,
    validate_eval_response,
)
from jobsearch.models import Evaluation, FitBand, Job, JobStatus


def _make_job(job_id: str = "j1", **kw) -> Job:
    defaults = {
        "job_id": job_id,
        "dedup_key": f"test|dev|lahore_{job_id}",
        "company": "TestCo",
        "title": "Software Engineer",
        "location": "Lahore",
        "status": "New",
        "experience_range": "0-2 years",
        "key_skills": "React, Node.js",
        "description_summary": "Build web apps with React and Node.js",
    }
    defaults.update(kw)
    return Job(**defaults)


def _make_config() -> MagicMock:
    cfg = MagicMock()
    cfg.profile.positioning = ["Software Engineer", "Frontend Engineer"]
    cfg.profile.skills = {
        "frontend": ["React", "Next.js", "TypeScript"],
        "backend": ["Node.js", "Express", "MongoDB"],
    }
    cfg.profile.locations = {"base": "Lahore, Pakistan"}
    cfg.profile.experience_years = 1.5
    cfg.settings.filters = {
        "experience_months_max": 24,
        "location_priority": ["Lahore", "Islamabad", "Karachi"],
    }
    cfg.settings.bands = {"high": 80, "review": 65, "low": 50}
    cfg.settings.weights = ScoringWeights()
    return cfg


def _make_valid_response(job_ids: list[str]) -> list[dict]:
    return [
        {
            "job_id": jid,
            "role_fit": 80,
            "experience_fit": 90,
            "technical_fit": 85,
            "location_fit": 75,
            "seniority_fit": 95,
            "freshness_evidence": 60,
            "company_quality": 70,
            "hard_blockers": "",
            "missing_requirements": "AWS",
            "rationale": "Good React match",
            "next_action": "Apply",
        }
        for jid in job_ids
    ]


# ---------------------------------------------------------------------------
# export_eval_batch
# ---------------------------------------------------------------------------

class TestExportEvalBatch:
    def test_creates_file(self, tmp_path: Path):
        jobs = [_make_job()]
        path = export_eval_batch(jobs, _make_config(), tmp_path)
        assert path.exists()
        assert path.suffix == ".json"

    def test_contains_job_ids(self, tmp_path: Path):
        jobs = [_make_job("j1"), _make_job("j2")]
        path = export_eval_batch(jobs, _make_config(), tmp_path)
        data = json.loads(path.read_text(encoding="utf-8"))
        ids = [j["job_id"] for j in data["jobs"]]
        assert "j1" in ids
        assert "j2" in ids

    def test_profile_context_included(self, tmp_path: Path):
        path = export_eval_batch([_make_job()], _make_config(), tmp_path)
        data = json.loads(path.read_text(encoding="utf-8"))
        ctx = data["profile_context"]
        assert "skills" in ctx
        assert "positioning" in ctx
        assert ctx["experience_years"] == 1.5
        assert "Lahore" in ctx["base_location"]

    def test_rubric_included(self, tmp_path: Path):
        path = export_eval_batch([_make_job()], _make_config(), tmp_path)
        data = json.loads(path.read_text(encoding="utf-8"))
        assert "rubric" in data
        assert isinstance(data["rubric"], str)

    def test_untrusted_delimited(self, tmp_path: Path):
        path = export_eval_batch([_make_job()], _make_config(), tmp_path)
        data = json.loads(path.read_text(encoding="utf-8"))
        job_entry = data["jobs"][0]
        assert "UNTRUSTED_JOB_DESCRIPTION" in job_entry

    def test_pre_scores_present(self, tmp_path: Path):
        path = export_eval_batch([_make_job()], _make_config(), tmp_path)
        data = json.loads(path.read_text(encoding="utf-8"))
        assert "pre_score" in data["jobs"][0]
        assert isinstance(data["jobs"][0]["pre_score"], float)

    def test_empty_list_valid(self, tmp_path: Path):
        path = export_eval_batch([], _make_config(), tmp_path)
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["jobs"] == []


# ---------------------------------------------------------------------------
# validate_eval_response
# ---------------------------------------------------------------------------

class TestValidateEvalResponse:
    def test_valid_returns_empty(self):
        resp = _make_valid_response(["j1"])
        assert validate_eval_response(resp) == []

    def test_not_list_error(self):
        errs = validate_eval_response({"job_id": "j1"})
        assert any("array" in e.lower() for e in errs)

    def test_missing_job_id(self):
        resp = [{"role_fit": 80, "experience_fit": 80, "technical_fit": 80,
                 "location_fit": 80, "seniority_fit": 80, "freshness_evidence": 80,
                 "company_quality": 80}]
        errs = validate_eval_response(resp)
        assert any("job_id" in e for e in errs)

    def test_missing_dimension(self):
        resp = [{"job_id": "j1", "role_fit": 80}]
        errs = validate_eval_response(resp)
        assert len(errs) > 0

    def test_out_of_range_dimension(self):
        entry = {
            "job_id": "j1",
            "role_fit": 110,
            "experience_fit": 80, "technical_fit": 80, "location_fit": 80,
            "seniority_fit": 80, "freshness_evidence": 80, "company_quality": 80,
        }
        errs = validate_eval_response([entry])
        assert any("0-100" in e for e in errs)

    def test_negative_dimension(self):
        entry = {
            "job_id": "j1",
            "role_fit": -5,
            "experience_fit": 80, "technical_fit": 80, "location_fit": 80,
            "seniority_fit": 80, "freshness_evidence": 80, "company_quality": 80,
        }
        errs = validate_eval_response([entry])
        assert any("0-100" in e for e in errs)

    def test_non_numeric_dimension(self):
        entry = {
            "job_id": "j1",
            "role_fit": "high",
            "experience_fit": 80, "technical_fit": 80, "location_fit": 80,
            "seniority_fit": 80, "freshness_evidence": 80, "company_quality": 80,
        }
        errs = validate_eval_response([entry])
        assert any("numeric" in e for e in errs)

    def test_boundary_0_valid(self):
        entry = {
            "job_id": "j1",
            "role_fit": 0, "experience_fit": 0, "technical_fit": 0,
            "location_fit": 0, "seniority_fit": 0, "freshness_evidence": 0,
            "company_quality": 0,
        }
        assert validate_eval_response([entry]) == []

    def test_boundary_100_valid(self):
        entry = {
            "job_id": "j1",
            "role_fit": 100, "experience_fit": 100, "technical_fit": 100,
            "location_fit": 100, "seniority_fit": 100, "freshness_evidence": 100,
            "company_quality": 100,
        }
        assert validate_eval_response([entry]) == []

    def test_extra_fields_ok(self):
        resp = _make_valid_response(["j1"])
        resp[0]["bonus_field"] = "whatever"
        assert validate_eval_response(resp) == []

    def test_bool_score_rejected(self):
        resp = _make_valid_response(["j1"])
        resp[0]["role_fit"] = True
        assert any("numeric" in e for e in validate_eval_response(resp))

    def test_duplicate_job_id_rejected(self):
        resp = _make_valid_response(["j1", "j1"])
        assert any("duplicate" in e for e in validate_eval_response(resp))

    def test_non_string_job_id_rejected(self):
        resp = _make_valid_response(["j1"])
        resp[0]["job_id"] = 123
        assert any("job_id" in e for e in validate_eval_response(resp))

    def test_non_text_field_rejected(self):
        resp = _make_valid_response(["j1"])
        resp[0]["missing_requirements"] = 42
        assert any("missing_requirements" in e for e in validate_eval_response(resp))


class TestParseEvalText:
    def test_plain_json(self):
        assert parse_eval_text('[{"a": 1}]') == [{"a": 1}]

    def test_fenced_json(self):
        assert parse_eval_text('```json\n[{"a": 1}]\n```') == [{"a": 1}]

    def test_fenced_without_language(self):
        assert parse_eval_text('```\n[]\n```\n') == []

    def test_garbage_raises(self):
        with pytest.raises(json.JSONDecodeError):
            parse_eval_text("Here are the scores: ...")


# ---------------------------------------------------------------------------
# import_eval_results
# ---------------------------------------------------------------------------

class TestImportEvalResults:
    def test_stores_evaluation(self, tmp_db):
        insert_job(tmp_db, _make_job())
        resp = _make_valid_response(["j1"])
        result = import_eval_results(tmp_db, resp, _make_config())
        assert result.imported == 1
        ev = get_evaluation(tmp_db, "j1")
        assert ev is not None
        assert ev.role_fit == 80

    def test_computes_weighted_total(self, tmp_db):
        insert_job(tmp_db, _make_job())
        resp = _make_valid_response(["j1"])
        import_eval_results(tmp_db, resp, _make_config())
        ev = get_evaluation(tmp_db, "j1")
        assert ev.total_score > 0
        assert ev.total_score <= 100

    def test_assigns_band(self, tmp_db):
        insert_job(tmp_db, _make_job())
        resp = _make_valid_response(["j1"])
        import_eval_results(tmp_db, resp, _make_config())
        ev = get_evaluation(tmp_db, "j1")
        assert ev.fit_band in [b.value for b in FitBand]

    def test_merges_blockers(self, tmp_db):
        job = _make_job(experience_range="5 years")
        insert_job(tmp_db, job)
        resp = _make_valid_response(["j1"])
        resp[0]["hard_blockers"] = "requires US visa"
        import_eval_results(tmp_db, resp, _make_config())
        ev = get_evaluation(tmp_db, "j1")
        assert "requires US visa" in ev.hard_blockers
        assert "experience" in ev.hard_blockers

    def test_sets_evaluated_at(self, tmp_db):
        insert_job(tmp_db, _make_job())
        import_eval_results(tmp_db, _make_valid_response(["j1"]), _make_config())
        ev = get_evaluation(tmp_db, "j1")
        assert ev.evaluated_at != ""

    def test_nonexistent_job_skipped(self, tmp_db):
        resp = _make_valid_response(["nonexistent"])
        result = import_eval_results(tmp_db, resp, _make_config())
        assert result.skipped == 1
        assert result.imported == 0

    def test_bad_shape_rejects_all(self, tmp_db):
        insert_job(tmp_db, _make_job())
        result = import_eval_results(tmp_db, {"not": "a list"}, _make_config())
        assert result.errors > 0
        assert result.imported == 0
        assert get_evaluation(tmp_db, "j1") is None

    def test_hard_blocker_transitions_to_ineligible(self, tmp_db):
        job = _make_job(experience_range="5 years", status="New")
        insert_job(tmp_db, job)
        resp = _make_valid_response(["j1"])
        result = import_eval_results(tmp_db, resp, _make_config())
        assert result.hard_blocked == 1
        updated_job = get_job(tmp_db, "j1")
        assert updated_job.status == JobStatus.Ineligible.value

    def test_re_eval_overwrites(self, tmp_db):
        insert_job(tmp_db, _make_job())
        resp1 = _make_valid_response(["j1"])
        resp1[0]["role_fit"] = 50
        import_eval_results(tmp_db, resp1, _make_config())

        resp2 = _make_valid_response(["j1"])
        resp2[0]["role_fit"] = 95
        import_eval_results(tmp_db, resp2, _make_config())

        ev = get_evaluation(tmp_db, "j1")
        assert ev.role_fit == 95

    def test_roundtrip_export_import(self, tmp_db, tmp_path):
        insert_job(tmp_db, _make_job())
        cfg = _make_config()
        path = export_eval_batch([_make_job()], cfg, tmp_path)

        data = json.loads(path.read_text(encoding="utf-8"))
        job_ids = [j["job_id"] for j in data["jobs"]]
        resp = _make_valid_response(job_ids)
        result = import_eval_results(tmp_db, resp, cfg)
        assert result.imported == 1

    def test_multiple_jobs(self, tmp_db):
        for i in range(3):
            insert_job(tmp_db, _make_job(f"j{i}", dedup_key=f"test|dev|k{i}"))
        resp = _make_valid_response(["j0", "j1", "j2"])
        result = import_eval_results(tmp_db, resp, _make_config())
        assert result.imported == 3

    def test_hard_blocked_job_forced_to_skip_band(self, tmp_db):
        insert_job(tmp_db, _make_job(experience_range="5 years"))
        resp = _make_valid_response(["j1"])
        for dim in _DIMENSIONS:
            resp[0][dim] = 100
        import_eval_results(tmp_db, resp, _make_config())
        ev = get_evaluation(tmp_db, "j1")
        assert ev.total_score == 100.0
        assert ev.fit_band == FitBand.SKIP.value

    def test_claude_only_blocker_forces_skip_band(self, tmp_db):
        insert_job(tmp_db, _make_job())
        resp = _make_valid_response(["j1"])
        resp[0]["hard_blockers"] = "requires US citizenship"
        import_eval_results(tmp_db, resp, _make_config())
        assert get_evaluation(tmp_db, "j1").fit_band == FitBand.SKIP.value

    def test_list_valued_text_fields_accepted(self, tmp_db):
        insert_job(tmp_db, _make_job())
        resp = _make_valid_response(["j1"])
        resp[0]["hard_blockers"] = []
        resp[0]["missing_requirements"] = ["AWS", "Docker"]
        resp[0]["rationale"] = ["Strong React", "Lahore based"]
        result = import_eval_results(tmp_db, resp, _make_config())
        assert result.imported == 1
        ev = get_evaluation(tmp_db, "j1")
        assert ev.missing_requirements == "AWS; Docker"
        assert ev.hard_blockers == ""

    def test_invalid_entry_imports_nothing(self, tmp_db):
        insert_job(tmp_db, _make_job("j1"))
        insert_job(tmp_db, _make_job("j2", dedup_key="test|dev|k2"))
        resp = _make_valid_response(["j1", "j2"])
        resp[1]["rationale"] = {"bad": "object"}
        result = import_eval_results(tmp_db, resp, _make_config())
        assert result.imported == 0
        assert result.messages
        assert get_evaluation(tmp_db, "j1") is None

    def test_no_blocker_keeps_new_status(self, tmp_db):
        insert_job(tmp_db, _make_job(experience_range="0-1 years"))
        import_eval_results(tmp_db, _make_valid_response(["j1"]), _make_config())
        job = get_job(tmp_db, "j1")
        assert job.status == JobStatus.New.value

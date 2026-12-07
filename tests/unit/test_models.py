"""Tests for domain models: dataclasses, enums, serialization."""

from __future__ import annotations

import pytest

from jobsearch.models import (
    Application,
    Company,
    Evaluation,
    FitBand,
    Job,
    JobSource,
    JobStatus,
    StatusLogEntry,
)


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class TestJobStatus:
    def test_all_15_statuses(self):
        assert len(JobStatus) == 15

    def test_string_values(self):
        assert JobStatus.New.value == "New"
        assert JobStatus.FollowUpDue.value == "Follow-up Due"
        assert JobStatus.SubmissionUnconfirmed.value == "Submission unconfirmed"

    def test_is_str(self):
        assert isinstance(JobStatus.New, str)
        assert JobStatus.Applied == "Applied"

    def test_lookup_by_value(self):
        assert JobStatus("New") is JobStatus.New
        assert JobStatus("Rejected") is JobStatus.Rejected

    def test_invalid_value_raises(self):
        with pytest.raises(ValueError):
            JobStatus("nonexistent")


class TestFitBand:
    def test_all_4_bands(self):
        assert len(FitBand) == 4

    def test_values(self):
        assert FitBand.HIGH.value == "High priority"
        assert FitBand.SKIP.value == "Do not prioritize"

    def test_is_str(self):
        assert isinstance(FitBand.HIGH, str)


# ---------------------------------------------------------------------------
# Job
# ---------------------------------------------------------------------------

class TestJob:
    def _make(self, **overrides) -> Job:
        defaults = {
            "job_id": "abc123",
            "dedup_key": "acme|dev|lahore",
            "company": "Acme",
            "title": "Dev",
        }
        defaults.update(overrides)
        return Job(**defaults)

    def test_defaults(self):
        j = self._make()
        assert j.status == "New"
        assert j.location == ""
        assert j.salary == ""

    def test_to_dict(self):
        j = self._make(location="Lahore")
        d = j.to_dict()
        assert isinstance(d, dict)
        assert d["job_id"] == "abc123"
        assert d["location"] == "Lahore"
        assert d["status"] == "New"

    def test_to_dict_has_all_fields(self):
        j = self._make()
        d = j.to_dict()
        assert len(d) == 29  # 4 required + 15 optional + 10 refresh fields (schema v2)

    def test_from_row(self):
        row = {
            "job_id": "x1", "dedup_key": "k", "company": "Co", "title": "T",
            "location": "Lahore", "status": "Applied",
        }
        j = Job.from_row(row)
        assert j.job_id == "x1"
        assert j.location == "Lahore"
        assert j.status == "Applied"

    def test_from_row_ignores_extra_keys(self):
        row = {
            "job_id": "x1", "dedup_key": "k", "company": "Co", "title": "T",
            "unknown_col": "ignored",
        }
        j = Job.from_row(row)
        assert j.job_id == "x1"

    def test_from_row_missing_optional_uses_defaults(self):
        row = {"job_id": "x1", "dedup_key": "k", "company": "Co", "title": "T"}
        j = Job.from_row(row)
        assert j.location == ""
        assert j.status == "New"

    def test_roundtrip_to_dict_from_row(self):
        original = self._make(location="Karachi", status="Shortlisted")
        d = original.to_dict()
        restored = Job.from_row(d)
        assert restored.job_id == original.job_id
        assert restored.location == original.location
        assert restored.status == original.status


# ---------------------------------------------------------------------------
# JobSource
# ---------------------------------------------------------------------------

class TestJobSource:
    def test_to_dict(self):
        js = JobSource(job_id="j1", source="greenhouse", source_url="https://example.com")
        d = js.to_dict()
        assert d["source"] == "greenhouse"

    def test_from_row(self):
        row = {"job_id": "j1", "source": "lever", "source_url": "https://x.com"}
        js = JobSource.from_row(row)
        assert js.source == "lever"


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------

class TestEvaluation:
    def test_defaults(self):
        e = Evaluation(job_id="j1")
        assert e.total_score == 0.0
        assert e.fit_band == ""

    def test_to_dict(self):
        e = Evaluation(job_id="j1", total_score=85.5, fit_band="High priority")
        d = e.to_dict()
        assert d["total_score"] == 85.5

    def test_from_row(self):
        row = {"job_id": "j1", "total_score": 72.0, "fit_band": "Worth reviewing"}
        e = Evaluation.from_row(row)
        assert e.total_score == 72.0


# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------

class TestApplication:
    def test_defaults(self):
        a = Application(job_id="j1")
        assert a.channel == ""
        assert a.outcome == ""

    def test_roundtrip(self):
        a = Application(job_id="j1", channel="email", status="sent")
        d = a.to_dict()
        restored = Application.from_row(d)
        assert restored.channel == "email"


# ---------------------------------------------------------------------------
# Company
# ---------------------------------------------------------------------------

class TestCompany:
    def test_defaults(self):
        c = Company(company="Acme")
        assert c.website == ""

    def test_from_row(self):
        c = Company.from_row({"company": "Beta", "ats_type": "greenhouse"})
        assert c.ats_type == "greenhouse"


# ---------------------------------------------------------------------------
# StatusLogEntry
# ---------------------------------------------------------------------------

class TestStatusLogEntry:
    def test_to_dict_excludes_id(self):
        s = StatusLogEntry(job_id="j1", from_status="New", to_status="Applied", at="2026-01-01", id=42)
        d = s.to_dict()
        assert "id" not in d
        assert d["job_id"] == "j1"

    def test_from_row_with_id(self):
        row = {"job_id": "j1", "from_status": "New", "to_status": "Applied", "at": "2026-01-01", "id": 7, "note": "test"}
        s = StatusLogEntry.from_row(row)
        assert s.id == 7
        assert s.note == "test"

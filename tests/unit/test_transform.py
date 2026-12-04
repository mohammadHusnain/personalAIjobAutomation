"""Tests for RawListing → Job transform."""

from __future__ import annotations

from jobsearch.models import JobStatus
from jobsearch.sources.base import RawListing
from jobsearch.sources.transform import raw_to_job


def _make_raw(**overrides) -> RawListing:
    defaults = dict(
        source_name="test_source",
        company_raw="Acme Inc.",
        title_raw="Junior Software Engineer",
        location_raw="Lahore, Pakistan",
        url="https://example.com/job/1",
        posted_date_raw="2026-12-01",
        description_raw="<p>Great opportunity for a junior developer.</p>",
        work_mode_raw="remote",
        experience_raw="0-2 years",
        salary_raw="PKR 80,000",
        skills_raw=["React", "Node.js"],
    )
    defaults.update(overrides)
    return RawListing(**defaults)


class TestRawToJob:
    def test_basic_fields(self):
        job = raw_to_job(_make_raw())
        assert job.company == "Acme Inc."
        assert job.title == "Junior Software Engineer"
        assert job.location == "Lahore"
        assert job.work_mode == "remote"
        assert job.experience_range == "0-2 years"
        assert job.salary == "PKR 80,000"
        assert job.key_skills == "React, Node.js"
        assert job.source == "test_source"

    def test_dedup_key_format(self):
        job = raw_to_job(_make_raw())
        parts = job.dedup_key.split("|")
        assert len(parts) == 3
        assert parts[0] == "acme"  # "Inc." stripped, lowered

    def test_status_is_new(self):
        job = raw_to_job(_make_raw())
        assert job.status == JobStatus.New.value

    def test_job_id_generated(self):
        job = raw_to_job(_make_raw())
        assert len(job.job_id) == 12
        assert job.job_id.isalnum()

    def test_discovered_at_set(self):
        job = raw_to_job(_make_raw())
        assert job.discovered_at != ""
        assert "T" in job.discovered_at  # ISO format

    def test_bad_url_becomes_empty(self):
        job = raw_to_job(_make_raw(url="javascript:alert(1)"))
        assert job.source_url == ""
        assert job.official_job_url == ""

    def test_html_stripped_from_description(self):
        job = raw_to_job(_make_raw(description_raw="<b>Bold</b> text"))
        assert "<b>" not in job.description_summary
        assert "Bold text" in job.description_summary

    def test_date_normalized(self):
        job = raw_to_job(_make_raw(posted_date_raw="Dec 01, 2026"))
        assert job.posted_date == "2026-12-01"

    def test_empty_skills(self):
        job = raw_to_job(_make_raw(skills_raw=[]))
        assert job.key_skills == ""

    def test_apply_url_from_extra(self):
        raw = _make_raw()
        raw.extra["apply_url"] = "https://example.com/apply/1"
        job = raw_to_job(raw)
        assert job.application_url == "https://example.com/apply/1"

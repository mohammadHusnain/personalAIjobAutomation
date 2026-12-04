"""Tests for dedup key generation."""

from __future__ import annotations

from jobsearch.sources.dedup import make_dedup_key


class TestMakeDedupKey:
    def test_deterministic(self):
        a = make_dedup_key("Acme Inc", "Software Engineer", "Lahore")
        b = make_dedup_key("Acme Inc", "Software Engineer", "Lahore")
        assert a == b

    def test_normalizes_company_suffix(self):
        a = make_dedup_key("Systems Ltd", "Dev", "Lahore")
        b = make_dedup_key("Systems Pvt. Ltd.", "Dev", "Lahore")
        assert a == b

    def test_normalizes_title_noise(self):
        a = make_dedup_key("Acme", "Software Engineer", "Lahore")
        b = make_dedup_key("Acme", "Software Engineer (URGENT)", "Lahore")
        assert a == b

    def test_normalizes_location_alias(self):
        a = make_dedup_key("Acme", "Dev", "LHR")
        b = make_dedup_key("Acme", "Dev", "Lahore, Pakistan")
        assert a == b

    def test_different_jobs_differ(self):
        a = make_dedup_key("Acme", "Frontend Developer", "Lahore")
        b = make_dedup_key("Acme", "Backend Developer", "Lahore")
        assert a != b

    def test_different_companies_differ(self):
        a = make_dedup_key("Acme", "Dev", "Lahore")
        b = make_dedup_key("Globex", "Dev", "Lahore")
        assert a != b

    def test_pipe_separated_format(self):
        key = make_dedup_key("Acme Inc", "Software Engineer", "Lahore")
        parts = key.split("|")
        assert len(parts) == 3

    def test_all_lowercase(self):
        key = make_dedup_key("ACME", "SOFTWARE ENGINEER", "LAHORE")
        assert key == key.lower()

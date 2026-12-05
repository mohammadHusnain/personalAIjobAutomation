"""Tests for application DB helpers and status counts."""

from __future__ import annotations

import sqlite3

import pytest

from jobsearch.db import (
    count_by_status,
    get_application,
    insert_job,
    list_applications,
    upsert_application,
)
from jobsearch.models import Application, Job


def _job(conn, job_id, status="New"):
    insert_job(conn, Job(job_id=job_id, dedup_key=f"k|{job_id}", company="A",
                         title="Dev", status=status))


class TestApplicationCrud:
    def test_roundtrip(self, tmp_db):
        _job(tmp_db, "j1")
        upsert_application(tmp_db, Application(job_id="j1", channel="portal",
                                               submission_confirmation="REF"))
        app = get_application(tmp_db, "j1")
        assert app.channel == "portal"
        assert app.submission_confirmation == "REF"

    def test_get_nonexistent(self, tmp_db):
        assert get_application(tmp_db, "nope") is None

    def test_overwrite(self, tmp_db):
        _job(tmp_db, "j1")
        upsert_application(tmp_db, Application(job_id="j1", status="Preparing"))
        upsert_application(tmp_db, Application(job_id="j1", status="Approved"))
        assert get_application(tmp_db, "j1").status == "Approved"

    def test_fk_constraint(self, tmp_db):
        with pytest.raises(sqlite3.IntegrityError):
            upsert_application(tmp_db, Application(job_id="ghost"))

    def test_list_filter_and_order(self, tmp_db):
        for i, (st, d) in enumerate([("Applied", "2026-12-01"), ("Applied", "2026-12-03"),
                                     ("Approved", "")]):
            _job(tmp_db, f"j{i}")
            upsert_application(tmp_db, Application(job_id=f"j{i}", status=st, applied_date=d))
        applied = list_applications(tmp_db, status="Applied")
        assert [a.job_id for a in applied] == ["j1", "j0"]
        assert len(list_applications(tmp_db)) == 3

    def test_list_limit(self, tmp_db):
        for i in range(4):
            _job(tmp_db, f"j{i}")
            upsert_application(tmp_db, Application(job_id=f"j{i}"))
        assert len(list_applications(tmp_db, limit=2)) == 2


class TestCountByStatus:
    def test_empty(self, tmp_db):
        assert count_by_status(tmp_db) == {}

    def test_counts(self, tmp_db):
        _job(tmp_db, "j1")
        _job(tmp_db, "j2")
        _job(tmp_db, "j3", status="Applied")
        assert count_by_status(tmp_db) == {"New": 2, "Applied": 1}

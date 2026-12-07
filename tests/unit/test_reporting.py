"""Tests for daily and weekly markdown reports."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from jobsearch.db import insert_job, update_job_status, upsert_evaluation
from jobsearch.models import Evaluation, Job
from jobsearch.reporting import build_daily_report, build_weekly_report, write_report

TODAY = date(2026, 12, 4)


def _insert(conn, job_id, status="New", discovered_at="2026-12-04T09:00:00+00:00", **kw):
    insert_job(conn, Job(
        job_id=job_id, dedup_key=f"k|{job_id}", company=kw.pop("company", "Acme"),
        title=kw.pop("title", "Dev"), location="Lahore", status=status,
        discovered_at=discovered_at, **kw,
    ))


class TestDailyReport:
    def test_empty_db(self, tmp_db):
        text = build_daily_report(tmp_db, today=TODAY)
        assert "Daily Digest — 2026-12-04" in text
        assert "No jobs in the database yet" in text

    def test_pipeline_counts(self, tmp_db):
        _insert(tmp_db, "j1")
        _insert(tmp_db, "j2")
        _insert(tmp_db, "j3", status="Shortlisted")
        text = build_daily_report(tmp_db, today=TODAY)
        assert "| New | 2 |" in text
        assert "| Shortlisted | 1 |" in text

    def test_discovered_today_only(self, tmp_db):
        _insert(tmp_db, "j1", title="Today Job")
        _insert(tmp_db, "j2", title="Old Job", discovered_at="2026-11-01T09:00:00+00:00")
        text = build_daily_report(tmp_db, today=TODAY)
        assert "Discovered today (1)" in text
        assert "Today Job" in text
        assert "Old Job" not in text.split("## Discovered today")[1].split("##")[0]

    def test_top_opportunities_excludes_applied(self, tmp_db):
        _insert(tmp_db, "j1", title="Open Role")
        _insert(tmp_db, "j2", status="Applied", title="Done Role")
        upsert_evaluation(tmp_db, Evaluation(job_id="j1", total_score=88, fit_band="High priority"))
        upsert_evaluation(tmp_db, Evaluation(job_id="j2", total_score=95, fit_band="High priority"))
        section = build_daily_report(tmp_db, today=TODAY).split("## Top open opportunities")[1]
        section = section.split("##")[0]
        assert "Open Role" in section
        assert "Done Role" not in section

    def test_review_queue_and_follow_ups(self, tmp_db):
        _insert(tmp_db, "j1", status="Preparing", title="Prep Role")
        _insert(tmp_db, "j2", status="Follow-up Due", title="Chase Role")
        text = build_daily_report(tmp_db, today=TODAY)
        assert "Awaiting your approval (1)" in text
        assert "Prep Role" in text
        assert "Follow-ups due (1)" in text
        assert "Chase Role" in text

    def test_status_changes_today(self, tmp_db):
        _insert(tmp_db, "j1")
        update_job_status(tmp_db, "j1", "Shortlisted")
        text = build_daily_report(tmp_db, today=date.today())
        assert "New -> Shortlisted" in text

    def test_pipe_in_title_escaped(self, tmp_db):
        _insert(tmp_db, "j1", title="Dev | Remote")
        upsert_evaluation(tmp_db, Evaluation(job_id="j1", total_score=80, fit_band="High priority"))
        text = build_daily_report(tmp_db, today=TODAY)
        assert "Dev \\| Remote" in text


class TestWeeklyReport:
    def test_empty_db(self, tmp_db):
        text = build_weekly_report(tmp_db, today=TODAY)
        assert "Weekly Summary — 2026-11-28 to 2026-12-04" in text
        assert "| Discovered | 0 |" in text

    def test_counts_discovered_in_window(self, tmp_db):
        _insert(tmp_db, "j1", discovered_at="2026-12-01T00:00:00+00:00")
        _insert(tmp_db, "j2", discovered_at="2026-11-28T00:00:00+00:00")
        _insert(tmp_db, "j3", discovered_at="2026-11-20T00:00:00+00:00")
        text = build_weekly_report(tmp_db, today=TODAY)
        assert "| Discovered | 2 |" in text

    def test_band_distribution(self, tmp_db):
        _insert(tmp_db, "j1")
        _insert(tmp_db, "j2")
        upsert_evaluation(tmp_db, Evaluation(job_id="j1", fit_band="High priority",
                                             evaluated_at="2026-12-03T10:00:00+00:00"))
        upsert_evaluation(tmp_db, Evaluation(job_id="j2", fit_band="Low priority",
                                             evaluated_at="2026-12-02T10:00:00+00:00"))
        text = build_weekly_report(tmp_db, today=TODAY)
        assert "| Evaluated | 2 |" in text
        assert "| High priority | 1 |" in text
        assert "| Low priority | 1 |" in text

    def test_funnel_counts_transitions(self, tmp_db):
        _insert(tmp_db, "j1")
        update_job_status(tmp_db, "j1", "Shortlisted")
        text = build_weekly_report(tmp_db, today=date.today())
        assert "| Shortlisted | 1 |" in text


class TestWriteReport:
    def test_writes_file(self, tmp_path: Path):
        p = write_report("# hi", tmp_path / "reports", "daily", today=TODAY)
        assert p.name == "daily_2026-12-04.md"
        assert p.read_text(encoding="utf-8") == "# hi"

    def test_overwrites_same_day(self, tmp_path: Path):
        write_report("first", tmp_path, "weekly", today=TODAY)
        p = write_report("second", tmp_path, "weekly", today=TODAY)
        assert p.read_text(encoding="utf-8") == "second"


class TestLocalDates:
    """UTC timestamps must be bucketed by the local calendar day (UTC+5 at night is 'tomorrow')."""

    def test_utc_evening_counts_as_next_local_day(self, tmp_db, monkeypatch):
        import time
        monkeypatch.setenv("TZ", "Asia/Karachi")
        if hasattr(time, "tzset"):
            time.tzset()
        _insert(tmp_db, "j1", discovered_at="2026-12-06T20:30:00+00:00")
        row = tmp_db.execute("SELECT date(discovered_at, 'localtime') FROM jobs").fetchone()[0]
        local_day = row
        text = build_daily_report(tmp_db, today=date.fromisoformat(local_day))
        assert "Discovered today (1)" in text

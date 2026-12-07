"""Tests for database: migrations, CRUD, dedup, status log, WAL mode."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from jobsearch.db import (
    MIGRATIONS,
    count_jobs,
    get_connection,
    get_job,
    get_status_log,
    insert_job,
    job_exists,
    list_jobs,
    migrate,
    schema_version,
    table_exists,
    update_job_status,
    upsert_source_ref,
)
from jobsearch.models import Job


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


# ---------------------------------------------------------------------------
# Connection & WAL
# ---------------------------------------------------------------------------

class TestConnection:
    def test_creates_db_file(self, tmp_path: Path):
        db_path = tmp_path / "sub" / "test.db"
        conn = get_connection(db_path)
        assert db_path.exists()
        conn.close()

    def test_wal_mode_enabled(self, tmp_path: Path):
        conn = get_connection(tmp_path / "test.db")
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode == "wal"
        conn.close()

    def test_foreign_keys_enabled(self, tmp_path: Path):
        conn = get_connection(tmp_path / "test.db")
        fk = conn.execute("PRAGMA foreign_keys").fetchone()[0]
        assert fk == 1
        conn.close()

    def test_row_factory_is_row(self, tmp_path: Path):
        conn = get_connection(tmp_path / "test.db")
        assert conn.row_factory == sqlite3.Row
        conn.close()


# ---------------------------------------------------------------------------
# Migrations
# ---------------------------------------------------------------------------

class TestMigrations:
    def test_migrate_creates_all_tables(self, tmp_db):
        for t in ["jobs", "job_sources", "evaluation", "applications",
                   "companies", "sources", "status_log", "schema_version"]:
            assert table_exists(tmp_db, t), f"Missing table: {t}"

    def test_schema_version_is_latest(self, tmp_db):
        assert schema_version(tmp_db) == len(MIGRATIONS)

    def test_migrate_idempotent(self, tmp_db):
        migrate(tmp_db)
        migrate(tmp_db)
        assert schema_version(tmp_db) == len(MIGRATIONS)

    def test_schema_version_before_migrate(self, tmp_path: Path):
        conn = get_connection(tmp_path / "empty.db")
        assert schema_version(conn) == 0
        conn.close()

    def test_indexes_exist(self, tmp_db):
        rows = tmp_db.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'"
        ).fetchall()
        idx_names = {r[0] for r in rows}
        assert "idx_jobs_status" in idx_names
        assert "idx_jobs_dedup_key" in idx_names
        assert "idx_jobs_discovered_at" in idx_names
        assert "idx_status_log_job_id" in idx_names


# ---------------------------------------------------------------------------
# insert_job / get_job
# ---------------------------------------------------------------------------

class TestInsertGetJob:
    def test_insert_returns_true(self, tmp_db):
        assert insert_job(tmp_db, _make_job()) is True

    def test_get_job_after_insert(self, tmp_db):
        insert_job(tmp_db, _make_job())
        j = get_job(tmp_db, "j1")
        assert j is not None
        assert j.company == "Acme"
        assert j.title == "Dev"

    def test_get_job_nonexistent(self, tmp_db):
        assert get_job(tmp_db, "nope") is None

    def test_insert_duplicate_dedup_key_returns_false(self, tmp_db):
        insert_job(tmp_db, _make_job())
        dup = _make_job(job_id="j2")  # same dedup_key
        assert insert_job(tmp_db, dup) is False

    def test_insert_different_dedup_key_succeeds(self, tmp_db):
        insert_job(tmp_db, _make_job())
        other = _make_job(job_id="j2", dedup_key="beta|eng|karachi")
        assert insert_job(tmp_db, other) is True

    def test_all_fields_persisted(self, tmp_db):
        j = _make_job(
            work_mode="Remote", salary="50k-80k",
            official_job_url="https://example.com/j",
            description_summary="Build stuff",
        )
        insert_job(tmp_db, j)
        got = get_job(tmp_db, "j1")
        assert got.work_mode == "Remote"
        assert got.salary == "50k-80k"
        assert got.official_job_url == "https://example.com/j"
        assert got.description_summary == "Build stuff"


# ---------------------------------------------------------------------------
# job_exists
# ---------------------------------------------------------------------------

class TestJobExists:
    def test_exists_after_insert(self, tmp_db):
        insert_job(tmp_db, _make_job())
        assert job_exists(tmp_db, "acme|dev|lahore") is True

    def test_not_exists(self, tmp_db):
        assert job_exists(tmp_db, "nope|nope|nope") is False


# ---------------------------------------------------------------------------
# list_jobs / count_jobs
# ---------------------------------------------------------------------------

class TestListCountJobs:
    def test_list_empty(self, tmp_db):
        assert list_jobs(tmp_db) == []

    def test_list_returns_inserted(self, tmp_db):
        insert_job(tmp_db, _make_job())
        jobs = list_jobs(tmp_db)
        assert len(jobs) == 1
        assert jobs[0].job_id == "j1"

    def test_list_respects_limit(self, tmp_db):
        for i in range(5):
            insert_job(tmp_db, _make_job(job_id=f"j{i}", dedup_key=f"k{i}"))
        assert len(list_jobs(tmp_db, limit=3)) == 3

    def test_list_filters_by_status(self, tmp_db):
        insert_job(tmp_db, _make_job(job_id="j1", dedup_key="k1", status="New"))
        insert_job(tmp_db, _make_job(job_id="j2", dedup_key="k2", status="Applied"))
        assert len(list_jobs(tmp_db, status="New")) == 1
        assert len(list_jobs(tmp_db, status="Applied")) == 1
        assert len(list_jobs(tmp_db, status="Rejected")) == 0

    def test_count_all(self, tmp_db):
        assert count_jobs(tmp_db) == 0
        insert_job(tmp_db, _make_job())
        assert count_jobs(tmp_db) == 1

    def test_count_by_status(self, tmp_db):
        insert_job(tmp_db, _make_job(job_id="j1", dedup_key="k1", status="New"))
        insert_job(tmp_db, _make_job(job_id="j2", dedup_key="k2", status="Applied"))
        assert count_jobs(tmp_db, status="New") == 1
        assert count_jobs(tmp_db, status="Applied") == 1
        assert count_jobs(tmp_db, status="Rejected") == 0

    def test_list_ordered_by_discovered_at_desc(self, tmp_db):
        insert_job(tmp_db, _make_job(job_id="old", dedup_key="k1", discovered_at="2026-01-01"))
        insert_job(tmp_db, _make_job(job_id="new", dedup_key="k2", discovered_at="2026-12-01"))
        jobs = list_jobs(tmp_db)
        assert jobs[0].job_id == "new"
        assert jobs[1].job_id == "old"


# ---------------------------------------------------------------------------
# update_job_status / status_log
# ---------------------------------------------------------------------------

class TestUpdateStatusLog:
    def test_update_changes_status(self, tmp_db):
        insert_job(tmp_db, _make_job())
        update_job_status(tmp_db, "j1", "Shortlisted")
        j = get_job(tmp_db, "j1")
        assert j.status == "Shortlisted"

    def test_update_creates_log_entry(self, tmp_db):
        insert_job(tmp_db, _make_job())
        update_job_status(tmp_db, "j1", "Applied", note="sent email")
        log = get_status_log(tmp_db, "j1")
        assert len(log) == 1
        assert log[0].from_status == "New"
        assert log[0].to_status == "Applied"
        assert log[0].note == "sent email"

    def test_multiple_updates_append_to_log(self, tmp_db):
        insert_job(tmp_db, _make_job())
        update_job_status(tmp_db, "j1", "Shortlisted")
        update_job_status(tmp_db, "j1", "Applied")
        update_job_status(tmp_db, "j1", "Interview")
        log = get_status_log(tmp_db, "j1")
        assert len(log) == 3
        assert log[0].to_status == "Shortlisted"
        assert log[1].to_status == "Applied"
        assert log[2].to_status == "Interview"

    def test_update_nonexistent_job_raises(self, tmp_db):
        with pytest.raises(ValueError, match="Job not found"):
            update_job_status(tmp_db, "nonexistent", "Applied")

    def test_status_log_empty_initially(self, tmp_db):
        insert_job(tmp_db, _make_job())
        assert get_status_log(tmp_db, "j1") == []


# ---------------------------------------------------------------------------
# upsert_source_ref
# ---------------------------------------------------------------------------

class TestUpsertSourceRef:
    def test_inserts_source_ref(self, tmp_db):
        insert_job(tmp_db, _make_job())
        upsert_source_ref(tmp_db, "j1", "greenhouse", "https://example.com", "2026-01-01")
        rows = tmp_db.execute("SELECT * FROM job_sources WHERE job_id = ?", ("j1",)).fetchall()
        assert len(rows) == 1

    def test_duplicate_source_ref_ignored(self, tmp_db):
        insert_job(tmp_db, _make_job())
        upsert_source_ref(tmp_db, "j1", "greenhouse", "https://example.com", "2026-01-01")
        upsert_source_ref(tmp_db, "j1", "greenhouse", "https://example.com", "2026-01-01")
        rows = tmp_db.execute("SELECT * FROM job_sources WHERE job_id = ?", ("j1",)).fetchall()
        assert len(rows) == 1

    def test_multiple_sources_for_same_job(self, tmp_db):
        insert_job(tmp_db, _make_job())
        upsert_source_ref(tmp_db, "j1", "greenhouse", "https://gh.com", "2026-01-01")
        upsert_source_ref(tmp_db, "j1", "lever", "https://lever.co", "2026-01-02")
        rows = tmp_db.execute("SELECT * FROM job_sources WHERE job_id = ?", ("j1",)).fetchall()
        assert len(rows) == 2


# ---------------------------------------------------------------------------
# table_exists
# ---------------------------------------------------------------------------

class TestTableExists:
    def test_existing_table(self, tmp_db):
        assert table_exists(tmp_db, "jobs") is True

    def test_nonexistent_table(self, tmp_db):
        assert table_exists(tmp_db, "nonexistent") is False


class TestMigrationV2:
    """A v1 database with real data upgrades in place; nothing is lost."""

    def test_v1_to_v2_backfills_and_preserves_history(self, tmp_path):
        import sqlite3
        from jobsearch.db import MIGRATIONS, _apply_script
        path = tmp_path / "old.db"
        raw = sqlite3.connect(str(path))
        raw.row_factory = sqlite3.Row
        raw.execute("CREATE TABLE schema_version (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
        _apply_script(raw, MIGRATIONS[0])
        raw.execute("INSERT INTO schema_version VALUES (1, '2026-12-01')")
        raw.execute("INSERT INTO jobs (job_id, dedup_key, company, title, posted_date, official_job_url, "
                    "discovered_at, status) VALUES ('a', 'k', 'Acme', 'Dev', '2026-12-01', "
                    "'https://x.example/j/1?utm_source=z', '2026-12-02T00:00:00+00:00', 'Applied')")
        raw.execute("INSERT INTO applications (job_id, channel, submission_confirmation) VALUES ('a', 'portal', 'C1')")
        raw.execute("INSERT INTO status_log (job_id, from_status, to_status, at) VALUES ('a', 'New', 'Applied', 'x')")
        raw.commit(); raw.close()

        conn = get_connection(path)
        migrate(conn)
        assert schema_version(conn) == len(MIGRATIONS)
        row = conn.execute("SELECT * FROM jobs WHERE job_id = 'a'").fetchone()
        assert row["posted_at"] == "2026-11-30T19:00:00+00:00" and row["posted_precision"] == "date"
        assert row["canonical_url"] == "https://x.example/j/1" and row["status"] == "Applied"
        assert conn.execute("SELECT submission_confirmation FROM applications").fetchone()[0] == "C1"
        assert conn.execute("SELECT COUNT(*) FROM status_log").fetchone()[0] == 1
        migrate(conn)                       # idempotent
        assert schema_version(conn) == len(MIGRATIONS)
        conn.close()

    def test_interrupted_v2_can_rerun(self, tmp_path):
        from jobsearch.db import MIGRATIONS, _apply_script
        conn = get_connection(tmp_path / "x.db")
        conn.execute("CREATE TABLE schema_version (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
        _apply_script(conn, MIGRATIONS[0])
        conn.execute("INSERT INTO schema_version VALUES (1, 'x')")
        conn.execute("ALTER TABLE jobs ADD COLUMN source_job_id TEXT DEFAULT ''")   # half-applied v2
        conn.commit()
        migrate(conn)
        assert schema_version(conn) == len(MIGRATIONS)
        conn.close()


def test_concurrent_first_migrations_apply_once(tmp_path):
    """Scheduled refresh and web app opening a fresh/old DB at the same moment."""
    import threading
    path = tmp_path / "race.db"
    errors: list[Exception] = []
    barrier = threading.Barrier(4, timeout=60)

    def worker():
        try:
            conn = get_connection(path)
            barrier.wait()
            migrate(conn)
            conn.close()
        except Exception as exc:  # pragma: no cover - the assertion below reports it
            errors.append(exc)
            barrier.abort()

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert errors == []
    conn = get_connection(path)
    assert [r[0] for r in conn.execute("SELECT version FROM schema_version ORDER BY version")] == list(range(1, len(MIGRATIONS) + 1))
    conn.close()

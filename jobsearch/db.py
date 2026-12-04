"""SQLite access, schema migrations, and data helpers (PRD §11)."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import Job, JobSource, StatusLogEntry

# ---------------------------------------------------------------------------
# Schema migrations — ordered list, each applied once.
# ---------------------------------------------------------------------------

MIGRATIONS: list[str] = [
    # v1 — initial schema (all 7 tables from PRD §11.2)
    """\
    CREATE TABLE IF NOT EXISTS jobs (
        job_id              TEXT PRIMARY KEY,
        dedup_key           TEXT NOT NULL UNIQUE,
        company             TEXT NOT NULL,
        title               TEXT NOT NULL,
        role_family         TEXT DEFAULT '',
        location            TEXT DEFAULT '',
        work_mode           TEXT DEFAULT '',
        country_eligibility TEXT DEFAULT '',
        experience_range    TEXT DEFAULT '',
        key_skills          TEXT DEFAULT '',
        salary              TEXT DEFAULT '',
        posted_date         TEXT DEFAULT '',
        discovered_at       TEXT DEFAULT '',
        source              TEXT DEFAULT '',
        source_url          TEXT DEFAULT '',
        official_job_url    TEXT DEFAULT '',
        application_url     TEXT DEFAULT '',
        description_summary TEXT DEFAULT '',
        status              TEXT DEFAULT 'New'
    );

    CREATE TABLE IF NOT EXISTS job_sources (
        job_id        TEXT NOT NULL REFERENCES jobs(job_id),
        source        TEXT NOT NULL,
        source_url    TEXT NOT NULL,
        discovered_at TEXT DEFAULT '',
        UNIQUE(job_id, source, source_url)
    );

    CREATE TABLE IF NOT EXISTS evaluation (
        job_id               TEXT PRIMARY KEY REFERENCES jobs(job_id),
        role_fit             REAL DEFAULT 0,
        experience_fit       REAL DEFAULT 0,
        technical_fit        REAL DEFAULT 0,
        location_fit         REAL DEFAULT 0,
        seniority_fit        REAL DEFAULT 0,
        freshness_evidence   REAL DEFAULT 0,
        company_quality      REAL DEFAULT 0,
        total_score          REAL DEFAULT 0,
        pre_score            REAL DEFAULT 0,
        fit_band             TEXT DEFAULT '',
        hard_blockers        TEXT DEFAULT '',
        missing_requirements TEXT DEFAULT '',
        rationale            TEXT DEFAULT '',
        next_action          TEXT DEFAULT '',
        evaluated_at         TEXT DEFAULT ''
    );

    CREATE TABLE IF NOT EXISTS applications (
        job_id                  TEXT PRIMARY KEY REFERENCES jobs(job_id),
        applied_date            TEXT DEFAULT '',
        channel                 TEXT DEFAULT '',
        cv_version              TEXT DEFAULT '',
        cover_note_path         TEXT DEFAULT '',
        recipient               TEXT DEFAULT '',
        approval_note           TEXT DEFAULT '',
        approval_at             TEXT DEFAULT '',
        submission_confirmation TEXT DEFAULT '',
        status                  TEXT DEFAULT '',
        follow_up_date          TEXT DEFAULT '',
        response                TEXT DEFAULT '',
        outcome                 TEXT DEFAULT '',
        notes                   TEXT DEFAULT ''
    );

    CREATE TABLE IF NOT EXISTS companies (
        company              TEXT PRIMARY KEY,
        website              TEXT DEFAULT '',
        careers_url          TEXT DEFAULT '',
        ats_type             TEXT DEFAULT '',
        location             TEXT DEFAULT '',
        product_industry     TEXT DEFAULT '',
        careers_checked_date TEXT DEFAULT '',
        public_contact       TEXT DEFAULT '',
        contact_source       TEXT DEFAULT '',
        research_notes       TEXT DEFAULT ''
    );

    CREATE TABLE IF NOT EXISTS sources (
        source            TEXT PRIMARY KEY,
        source_type       TEXT DEFAULT '',
        docs_url          TEXT DEFAULT '',
        search_method     TEXT DEFAULT '',
        auth              TEXT DEFAULT '',
        free_quota        TEXT DEFAULT '',
        terms_attribution TEXT DEFAULT '',
        last_tested       TEXT DEFAULT '',
        health            TEXT DEFAULT '',
        fallback          TEXT DEFAULT ''
    );

    CREATE TABLE IF NOT EXISTS status_log (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id      TEXT NOT NULL REFERENCES jobs(job_id),
        from_status TEXT NOT NULL,
        to_status   TEXT NOT NULL,
        at          TEXT NOT NULL,
        note        TEXT DEFAULT ''
    );

    CREATE INDEX IF NOT EXISTS idx_jobs_status        ON jobs(status);
    CREATE INDEX IF NOT EXISTS idx_jobs_dedup_key      ON jobs(dedup_key);
    CREATE INDEX IF NOT EXISTS idx_jobs_discovered_at  ON jobs(discovered_at);
    CREATE INDEX IF NOT EXISTS idx_status_log_job_id   ON status_log(job_id);
    """,
]


# ---------------------------------------------------------------------------
# Connection management
# ---------------------------------------------------------------------------

def get_connection(db_path: str | Path) -> sqlite3.Connection:
    """Open a SQLite connection with WAL mode and foreign keys enabled."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


# ---------------------------------------------------------------------------
# Migration runner
# ---------------------------------------------------------------------------

def _ensure_schema_version_table(conn: sqlite3.Connection) -> None:
    conn.execute("""\
        CREATE TABLE IF NOT EXISTS schema_version (
            version    INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL
        )
    """)


def _current_version(conn: sqlite3.Connection) -> int:
    row = conn.execute(
        "SELECT COALESCE(MAX(version), 0) FROM schema_version"
    ).fetchone()
    return row[0]


def migrate(conn: sqlite3.Connection) -> sqlite3.Connection:
    """Apply all pending migrations and return the connection."""
    _ensure_schema_version_table(conn)
    current = _current_version(conn)
    for i, sql in enumerate(MIGRATIONS, start=1):
        if i <= current:
            continue
        conn.executescript(sql)
        conn.execute(
            "INSERT INTO schema_version (version, applied_at) VALUES (?, ?)",
            (i, _now_iso()),
        )
        conn.commit()
    return conn


# ---------------------------------------------------------------------------
# Data helpers — all SQL parameterized (PRD §12.2)
# ---------------------------------------------------------------------------

def insert_job(conn: sqlite3.Connection, job: Job) -> bool:
    """Insert a job. Returns True if inserted, False if dedup_key already exists."""
    d = job.to_dict()
    cols = ", ".join(d.keys())
    placeholders = ", ".join(["?"] * len(d))
    try:
        conn.execute(
            f"INSERT OR IGNORE INTO jobs ({cols}) VALUES ({placeholders})",
            tuple(d.values()),
        )
        conn.commit()
        return conn.total_changes > 0
    except sqlite3.IntegrityError:
        return False


def get_job(conn: sqlite3.Connection, job_id: str) -> Job | None:
    """Fetch a single job by job_id."""
    row = conn.execute(
        "SELECT * FROM jobs WHERE job_id = ?", (job_id,)
    ).fetchone()
    if row is None:
        return None
    return Job.from_row(dict(row))


def list_jobs(
    conn: sqlite3.Connection,
    status: str | None = None,
    limit: int = 50,
) -> list[Job]:
    """List jobs, optionally filtered by status."""
    if status:
        rows = conn.execute(
            "SELECT * FROM jobs WHERE status = ? ORDER BY discovered_at DESC LIMIT ?",
            (status, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM jobs ORDER BY discovered_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [Job.from_row(dict(r)) for r in rows]


def update_job_status(
    conn: sqlite3.Connection,
    job_id: str,
    new_status: str,
    note: str = "",
) -> None:
    """Update a job's status and append to the status_log (never overwrite history)."""
    row = conn.execute(
        "SELECT status FROM jobs WHERE job_id = ?", (job_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"Job not found: {job_id}")
    old_status = row["status"]
    now = _now_iso()
    conn.execute(
        "UPDATE jobs SET status = ? WHERE job_id = ?",
        (new_status, job_id),
    )
    conn.execute(
        "INSERT INTO status_log (job_id, from_status, to_status, at, note) "
        "VALUES (?, ?, ?, ?, ?)",
        (job_id, old_status, new_status, now, note),
    )
    conn.commit()


def upsert_source_ref(
    conn: sqlite3.Connection,
    job_id: str,
    source: str,
    source_url: str,
    discovered_at: str,
) -> None:
    """Add a source reference for a job (for dedup merging)."""
    conn.execute(
        "INSERT OR IGNORE INTO job_sources (job_id, source, source_url, discovered_at) "
        "VALUES (?, ?, ?, ?)",
        (job_id, source, source_url, discovered_at),
    )
    conn.commit()


def job_exists(conn: sqlite3.Connection, dedup_key: str) -> bool:
    """Check if a job with this dedup_key already exists."""
    row = conn.execute(
        "SELECT 1 FROM jobs WHERE dedup_key = ?", (dedup_key,)
    ).fetchone()
    return row is not None


def count_jobs(conn: sqlite3.Connection, status: str | None = None) -> int:
    """Count jobs, optionally filtered by status."""
    if status:
        row = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE status = ?", (status,)
        ).fetchone()
    else:
        row = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()
    return row[0]


def get_status_log(conn: sqlite3.Connection, job_id: str) -> list[StatusLogEntry]:
    """Get the full status history for a job (append-only)."""
    rows = conn.execute(
        "SELECT * FROM status_log WHERE job_id = ? ORDER BY id",
        (job_id,),
    ).fetchall()
    return [StatusLogEntry.from_row(dict(r)) for r in rows]


def table_exists(conn: sqlite3.Connection, name: str) -> bool:
    """Check if a table exists in the database."""
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (name,),
    ).fetchone()
    return row is not None


def schema_version(conn: sqlite3.Connection) -> int:
    """Return the current schema version, or 0 if not migrated."""
    if not table_exists(conn, "schema_version"):
        return 0
    return _current_version(conn)


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

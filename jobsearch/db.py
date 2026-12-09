"""SQLite access, schema migrations, and data helpers (PRD §11)."""

from __future__ import annotations

import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import Application, Company, Evaluation, Job, JobSource, StatusLogEntry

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
    # v2 — refresh foundation: source ids, posting timestamps, change history, refresh runs.
    # Additive only; existing rows are backfilled by _backfill_v2().
    """\
    ALTER TABLE jobs ADD COLUMN source_job_id      TEXT DEFAULT '';
    ALTER TABLE jobs ADD COLUMN canonical_url      TEXT DEFAULT '';
    ALTER TABLE jobs ADD COLUMN posted_at          TEXT DEFAULT '';
    ALTER TABLE jobs ADD COLUMN posted_precision   TEXT DEFAULT '';
    ALTER TABLE jobs ADD COLUMN last_verified_at   TEXT DEFAULT '';
    ALTER TABLE jobs ADD COLUMN content_hash       TEXT DEFAULT '';
    ALTER TABLE jobs ADD COLUMN content_changed_at TEXT DEFAULT '';
    ALTER TABLE jobs ADD COLUMN experience_months  REAL;
    ALTER TABLE jobs ADD COLUMN eligibility_reason TEXT DEFAULT '';
    ALTER TABLE jobs ADD COLUMN pre_score          REAL;

    ALTER TABLE sources ADD COLUMN last_attempt_at TEXT DEFAULT '';
    ALTER TABLE sources ADD COLUMN last_success_at TEXT DEFAULT '';
    ALTER TABLE sources ADD COLUMN last_error      TEXT DEFAULT '';

    CREATE TABLE IF NOT EXISTS job_changes (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id     TEXT NOT NULL REFERENCES jobs(job_id),
        changed_at TEXT NOT NULL,
        field      TEXT NOT NULL,
        old_value  TEXT DEFAULT '',
        new_value  TEXT DEFAULT ''
    );

    CREATE TABLE IF NOT EXISTS refresh_runs (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        trigger      TEXT NOT NULL,
        started_at   TEXT NOT NULL,
        heartbeat_at TEXT NOT NULL,
        finished_at  TEXT DEFAULT '',
        status       TEXT NOT NULL,
        summary      TEXT DEFAULT '',
        error        TEXT DEFAULT ''
    );

    CREATE INDEX IF NOT EXISTS idx_jobs_posted_at       ON jobs(posted_at);
    CREATE INDEX IF NOT EXISTS idx_jobs_location_class  ON jobs(country_eligibility);
    CREATE INDEX IF NOT EXISTS idx_jobs_canonical_url   ON jobs(canonical_url);
    CREATE UNIQUE INDEX IF NOT EXISTS idx_jobs_source_job_id
        ON jobs(source, source_job_id) WHERE source_job_id != '';
    CREATE INDEX IF NOT EXISTS idx_job_changes_job_id   ON job_changes(job_id);
    CREATE INDEX IF NOT EXISTS idx_refresh_runs_status  ON refresh_runs(status);
    """,
    # v3 — visited-job tracking. A separate table, so refreshes (which rewrite job columns)
    # can never touch it, and opening a posting never touches status or applications.
    """    CREATE TABLE IF NOT EXISTS job_visits (
        job_id           TEXT PRIMARY KEY REFERENCES jobs(job_id),
        first_visited_at TEXT NOT NULL,
        last_visited_at  TEXT NOT NULL,
        visit_count      INTEGER NOT NULL DEFAULT 1,
        url              TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX IF NOT EXISTS idx_jobs_role_family ON jobs(role_family);
    """,
    # v4 — saved bookmarks. Separate from the application workflow (Shortlist) and from visits.
    """    CREATE TABLE IF NOT EXISTS job_saves (
        job_id   TEXT PRIMARY KEY REFERENCES jobs(job_id),
        saved_at TEXT NOT NULL
    );
    """,
    # v5 — covering index for the job list: filtering, counting and sorting read only these
    # small columns, never the rows (which hold long descriptions).
    """
    CREATE INDEX IF NOT EXISTS idx_jobs_listing ON jobs(
        posted_at, status, experience_months, role_family, country_eligibility, source,
        pre_score, discovered_at, company, job_id);
    """,
    # v6 — drop single-column indexes on low-variety columns: the planner preferred them over
    # idx_jobs_listing and then read every matching row; the covering index serves both filters.
    """
    DROP INDEX IF EXISTS idx_jobs_role_family;
    DROP INDEX IF EXISTS idx_jobs_location_class;
    """,
    # v7 — drop idx_jobs_posted_at: it repeats the first column of idx_jobs_listing, and the
    # planner preferred it for text searches, then read every recent row instead of filtering
    # status / experience in the covering index first (5-10x slower search on large data).
    """
    DROP INDEX IF EXISTS idx_jobs_posted_at;
    """,
]

# Python backfills run right after the matching migration (index = schema version).
_BACKFILLS: dict[int, str] = {2: "_backfill_v2"}


# ---------------------------------------------------------------------------
# Connection management
# ---------------------------------------------------------------------------

def get_connection(db_path: str | Path) -> sqlite3.Connection:
    """Open a SQLite connection with WAL mode and foreign keys enabled."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    # timeout: a scheduled refresh and the web app may write at the same moment.
    conn = sqlite3.connect(str(db_path), timeout=30)
    conn.row_factory = sqlite3.Row
    # Switching to WAL needs a moment of exclusive access and SQLite reports "locked" at once
    # (no busy wait) if another process is opening the file, so retry briefly.
    for attempt in range(50):
        try:
            conn.execute("PRAGMA journal_mode=WAL").fetchall()
            break
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc) or attempt == 49:
                raise
            time.sleep(0.1)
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
    """Apply all pending migrations and return the connection.

    Safe when several processes start at once (scheduled refresh + web app): each step runs
    under SQLite's write lock and re-checks the version, so it is applied exactly once.
    """
    _ensure_schema_version_table(conn)
    conn.commit()
    for i, sql in enumerate(MIGRATIONS, start=1):
        if i <= _current_version(conn):
            continue
        conn.execute("BEGIN IMMEDIATE")
        try:
            if i <= _current_version(conn):  # another process applied it while we waited
                conn.execute("COMMIT")
                continue
            _apply_script(conn, sql, commit=False)
            if i in _BACKFILLS:
                globals()[_BACKFILLS[i]](conn)
            conn.execute(
                "INSERT INTO schema_version (version, applied_at) VALUES (?, ?)",
                (i, _now_iso()),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    return conn


def _apply_script(conn: sqlite3.Connection, sql: str, commit: bool = True) -> None:
    """Run a migration statement by statement. An ADD COLUMN that already exists (a previous
    attempt was interrupted before the version was recorded) is skipped, so re-running is safe."""
    for statement in (s.strip() for s in sql.split(";")):
        if not statement:
            continue
        try:
            conn.execute(statement)
        except sqlite3.OperationalError as exc:
            if "duplicate column name" not in str(exc):
                raise
    if commit:
        conn.commit()


def _backfill_v2(conn: sqlite3.Connection) -> None:
    """Fill v2 columns for jobs stored before v2. Existing dates were date-only."""
    from .sources.normalize import canonicalize_url, normalize_timestamp
    rows = conn.execute(
        "SELECT job_id, posted_date, official_job_url, discovered_at FROM jobs").fetchall()
    for r in rows:
        posted_at, precision = normalize_timestamp(r["posted_date"] or "")
        conn.execute(
            "UPDATE jobs SET posted_at = ?, posted_precision = ?, canonical_url = ?, "
            "last_verified_at = ?, content_changed_at = ? WHERE job_id = ?",
            (posted_at, precision, canonicalize_url(r["official_job_url"] or ""),
             r["discovered_at"] or "", r["discovered_at"] or "", r["job_id"]),
        )


# ---------------------------------------------------------------------------
# Data helpers — all SQL parameterized (PRD §12.2)
# ---------------------------------------------------------------------------

def insert_job(conn: sqlite3.Connection, job: Job) -> bool:
    """Insert a job. Returns True if inserted, False if dedup_key already exists."""
    d = job.to_dict()
    cols = ", ".join(d.keys())
    placeholders = ", ".join(["?"] * len(d))
    try:
        cursor = conn.execute(
            f"INSERT OR IGNORE INTO jobs ({cols}) VALUES ({placeholders})",
            tuple(d.values()),
        )
        conn.commit()
        return cursor.rowcount > 0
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


def list_unevaluated_jobs(
    conn: sqlite3.Connection,
    status: str | None = None,
    limit: int = 50,
) -> list[Job]:
    """Jobs that have no evaluation row yet, newest first."""
    clause = " AND j.status = ?" if status else ""
    params: tuple[Any, ...] = (status, limit) if status else (limit,)
    rows = conn.execute(
        "SELECT j.* FROM jobs j LEFT JOIN evaluation e ON j.job_id = e.job_id "
        f"WHERE e.job_id IS NULL{clause} ORDER BY j.discovered_at DESC LIMIT ?",
        params,
    ).fetchall()
    return [Job.from_row(dict(r)) for r in rows]


def search_jobs(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    band: str | None = None,
    source: str | None = None,
    query: str | None = None,
    include_inactive: bool = True,
    location_class: str | None = None,
    limit: int = 2000,
) -> list[dict[str, Any]]:
    """Jobs joined with their evaluation (if any), filtered. band='unscored' means no evaluation.

    include_inactive=False hides inactive and unverified jobs (unless that status is asked for).
    """
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("j.status = ?")
        params.append(status)
    if location_class:
        clauses.append("j.country_eligibility = ?")
        params.append(location_class)
    if band == "unscored":
        clauses.append("e.job_id IS NULL")
    elif band == "scored":
        clauses.append("e.job_id IS NOT NULL")
    elif band:
        clauses.append("e.fit_band = ?")
        params.append(band)
    if source:
        clauses.append("j.source = ?")
        params.append(source)
    if query:
        like = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        clauses.append(
            "(j.title LIKE ? ESCAPE '\\' OR j.company LIKE ? ESCAPE '\\' "
            "OR j.location LIKE ? ESCAPE '\\' OR j.key_skills LIKE ? ESCAPE '\\')"
        )
        params.extend([like] * 4)
    if not include_inactive and not status:
        clauses.append(f"j.status NOT IN ({', '.join('?' * len(HIDDEN_FROM_PRIMARY))})")
        params.extend(HIDDEN_FROM_PRIMARY)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    params.append(limit)
    rows = conn.execute(
        "SELECT j.*, e.total_score, e.fit_band, e.hard_blockers, e.evaluated_at "
        f"FROM jobs j LEFT JOIN evaluation e ON j.job_id = e.job_id{where} "
        "ORDER BY j.discovered_at DESC LIMIT ?",
        tuple(params),
    ).fetchall()
    return [dict(r) for r in rows]


def get_job_sources(conn: sqlite3.Connection, job_id: str) -> list[dict[str, Any]]:
    """Every source reference recorded for a job (one per site it was seen on)."""
    rows = conn.execute(
        "SELECT source, source_url, discovered_at FROM job_sources WHERE job_id = ? "
        "ORDER BY discovered_at",
        (job_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def recent_status_changes(conn: sqlite3.Connection, limit: int = 20) -> list[dict[str, Any]]:
    """Most recent status changes across all jobs, newest first."""
    rows = conn.execute(
        "SELECT s.job_id, s.from_status, s.to_status, s.at, s.note, j.company, j.title "
        "FROM status_log s INNER JOIN jobs j ON s.job_id = j.job_id "
        "ORDER BY s.id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]


def list_source_health(conn: sqlite3.Connection) -> dict[str, dict[str, str]]:
    """{source: {health, last_tested}} from the sources table."""
    rows = conn.execute("SELECT source, health, last_tested FROM sources").fetchall()
    return {r["source"]: {"health": r["health"] or "unknown", "last_tested": r["last_tested"] or ""}
            for r in rows}


def record_source_health(conn: sqlite3.Connection, source: str, health: str, tested_at: str) -> None:
    """Store the result of a live source check."""
    conn.execute("INSERT OR IGNORE INTO sources (source) VALUES (?)", (source,))
    conn.execute(
        "UPDATE sources SET health = ?, last_tested = ? WHERE source = ?",
        (health, tested_at, source),
    )
    conn.commit()


def get_job_id_by_dedup_key(conn: sqlite3.Connection, dedup_key: str) -> str | None:
    """Return the job_id holding this dedup_key, or None."""
    row = conn.execute(
        "SELECT job_id FROM jobs WHERE dedup_key = ?", (dedup_key,)
    ).fetchone()
    return row["job_id"] if row else None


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
# Company helpers
# ---------------------------------------------------------------------------

def upsert_company(conn: sqlite3.Connection, company: Company) -> None:
    """Insert or replace a company record."""
    d = company.to_dict()
    cols = ", ".join(d.keys())
    placeholders = ", ".join(["?"] * len(d))
    conn.execute(
        f"INSERT OR REPLACE INTO companies ({cols}) VALUES ({placeholders})",
        tuple(d.values()),
    )
    conn.commit()


def get_company(conn: sqlite3.Connection, company_name: str) -> Company | None:
    """Fetch a single company by name."""
    row = conn.execute(
        "SELECT * FROM companies WHERE company = ?", (company_name,)
    ).fetchone()
    if row is None:
        return None
    return Company.from_row(dict(row))


def list_companies(conn: sqlite3.Connection, limit: int = 50) -> list[Company]:
    """List companies ordered by name."""
    rows = conn.execute(
        "SELECT * FROM companies ORDER BY company ASC LIMIT ?",
        (limit,),
    ).fetchall()
    return [Company.from_row(dict(r)) for r in rows]


# ---------------------------------------------------------------------------
# Application helpers
# ---------------------------------------------------------------------------

def upsert_application(conn: sqlite3.Connection, app: Application) -> None:
    """Insert or replace an application record (primary key is job_id)."""
    d = app.to_dict()
    cols = ", ".join(d.keys())
    placeholders = ", ".join(["?"] * len(d))
    conn.execute(
        f"INSERT OR REPLACE INTO applications ({cols}) VALUES ({placeholders})",
        tuple(d.values()),
    )
    conn.commit()


def get_application(conn: sqlite3.Connection, job_id: str) -> Application | None:
    """Fetch a single application by job_id."""
    row = conn.execute(
        "SELECT * FROM applications WHERE job_id = ?", (job_id,)
    ).fetchone()
    if row is None:
        return None
    return Application.from_row(dict(row))


def list_applications(
    conn: sqlite3.Connection,
    status: str | None = None,
    limit: int = 50,
) -> list[Application]:
    """List applications, optionally filtered by status, newest applied first."""
    if status:
        rows = conn.execute(
            "SELECT * FROM applications WHERE status = ? "
            "ORDER BY applied_date DESC LIMIT ?",
            (status, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM applications ORDER BY applied_date DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [Application.from_row(dict(r)) for r in rows]


def count_by_status(conn: sqlite3.Connection) -> dict[str, int]:
    """Return {status: count} for all jobs."""
    rows = conn.execute(
        "SELECT status, COUNT(*) AS n FROM jobs GROUP BY status"
    ).fetchall()
    return {r["status"]: r["n"] for r in rows}


# ---------------------------------------------------------------------------
# Evaluation helpers
# ---------------------------------------------------------------------------

def upsert_evaluation(conn: sqlite3.Connection, ev: Evaluation) -> None:
    """Insert or replace an evaluation (primary key is job_id)."""
    d = ev.to_dict()
    cols = ", ".join(d.keys())
    placeholders = ", ".join(["?"] * len(d))
    conn.execute(
        f"INSERT OR REPLACE INTO evaluation ({cols}) VALUES ({placeholders})",
        tuple(d.values()),
    )
    conn.commit()


def get_evaluation(conn: sqlite3.Connection, job_id: str) -> Evaluation | None:
    """Fetch a single evaluation by job_id."""
    row = conn.execute(
        "SELECT * FROM evaluation WHERE job_id = ?", (job_id,)
    ).fetchone()
    if row is None:
        return None
    return Evaluation.from_row(dict(row))


def list_evaluations(
    conn: sqlite3.Connection,
    fit_band: str | None = None,
    min_score: float | None = None,
    limit: int = 50,
) -> list[Evaluation]:
    """List evaluations, optionally filtered by band and/or min score."""
    clauses: list[str] = []
    params: list[Any] = []
    if fit_band:
        clauses.append("fit_band = ?")
        params.append(fit_band)
    if min_score is not None:
        clauses.append("total_score >= ?")
        params.append(min_score)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    params.append(limit)
    rows = conn.execute(
        f"SELECT * FROM evaluation{where} ORDER BY total_score DESC LIMIT ?",
        tuple(params),
    ).fetchall()
    return [Evaluation.from_row(dict(r)) for r in rows]


INACTIVE_STATUSES: tuple[str, ...] = ("Ineligible", "Duplicate", "Closed", "Withdrawn")
# Primary results also leave out jobs whose eligibility could not be verified.
HIDDEN_FROM_PRIMARY: tuple[str, ...] = INACTIVE_STATUSES + ("Unverified",)


def set_job_classification(
    conn: sqlite3.Connection, job_id: str, role_family: str, country_eligibility: str,
) -> None:
    """Store the eligibility category and location class for a job."""
    conn.execute(
        "UPDATE jobs SET role_family = ?, country_eligibility = ? WHERE job_id = ?",
        (role_family, country_eligibility, job_id),
    )
    conn.commit()


def list_ranked_jobs(
    conn: sqlite3.Connection,
    fit_band: str | None = None,
    limit: int = 50,
    include_inactive: bool = False,
) -> list[tuple[Job, Evaluation]]:
    """Join jobs + evaluation, ordered by score DESC. Only evaluated jobs.

    Inactive and unverified jobs (ineligible, duplicate, closed, withdrawn, unverified) are
    excluded unless requested.
    """
    clauses: list[str] = []
    params: list[Any] = []
    if fit_band:
        clauses.append("e.fit_band = ?")
        params.append(fit_band)
    if not include_inactive:
        clauses.append(f"j.status NOT IN ({', '.join('?' * len(HIDDEN_FROM_PRIMARY))})")
        params.extend(HIDDEN_FROM_PRIMARY)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    params.append(limit)
    rows = conn.execute(
        "SELECT j.*, e.role_fit, e.experience_fit, e.technical_fit, "
        "e.location_fit, e.seniority_fit, e.freshness_evidence, "
        "e.company_quality, e.total_score, e.pre_score, e.fit_band, "
        "e.hard_blockers, e.missing_requirements, e.rationale, "
        "e.next_action, e.evaluated_at "
        # CROSS JOIN fixes the loop order: walk the (small) evaluation table and look each job up
        # by key, instead of scanning every job row (and its description) to find scored ones.
        f"FROM evaluation e CROSS JOIN jobs j ON j.job_id = e.job_id{where} "
        "ORDER BY e.total_score DESC, j.job_id LIMIT ?",
        tuple(params),
    ).fetchall()

    results: list[tuple[Job, Evaluation]] = []
    for r in rows:
        d = dict(r)
        job = Job.from_row(d)
        ev = Evaluation.from_row(d)
        results.append((job, ev))
    return results


# ---------------------------------------------------------------------------
# Refresh foundation (schema v2): dedup lookup, updates with history, lease lock
# ---------------------------------------------------------------------------

def content_hash(job: Job) -> str:
    """Hash of the fields a refresh compares; a different hash means the posting changed."""
    import hashlib
    from .models import TRACKED_JOB_FIELDS
    payload = "\x1f".join(str(getattr(job, f) or "") for f in TRACKED_JOB_FIELDS)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def find_existing_job(
    conn: sqlite3.Connection, *, source: str, source_job_id: str, canonical_url: str, dedup_key: str,
) -> Job | None:
    """Same posting already stored? Match by (source, source id), then canonical URL, then the
    exact normalized company|title|location key. Never by similar titles."""
    queries: list[tuple[str, tuple[Any, ...]]] = []
    if source_job_id:
        queries.append(("SELECT * FROM jobs WHERE source = ? AND source_job_id = ?", (source, source_job_id)))
    if canonical_url:
        queries.append(("SELECT * FROM jobs WHERE canonical_url = ? ORDER BY discovered_at LIMIT 1",
                        (canonical_url,)))
    queries.append(("SELECT * FROM jobs WHERE dedup_key = ?", (dedup_key,)))
    for sql, params in queries:
        row = conn.execute(sql, params).fetchone()
        if row is not None:
            return Job.from_row(dict(row))
    return None


def apply_job_update(conn: sqlite3.Connection, existing: Job, fresh: Job, now: str) -> list[str]:
    """Copy changed tracked fields from fresh onto the stored job, logging old/new values in
    job_changes. Status, first-discovered time and the stored ids are never touched.
    Returns the list of changed field names (empty if nothing changed)."""
    from .models import TRACKED_JOB_FIELDS
    changed = [f for f in TRACKED_JOB_FIELDS
               if (getattr(fresh, f) or "") != (getattr(existing, f) or "") and (getattr(fresh, f) or "")]
    if not changed:
        return []
    for f in changed:
        conn.execute(
            "INSERT INTO job_changes (job_id, changed_at, field, old_value, new_value) VALUES (?, ?, ?, ?, ?)",
            (existing.job_id, now, f, str(getattr(existing, f) or "")[:4000], str(getattr(fresh, f) or "")[:4000]),
        )
    clause = ", ".join(f"{f} = ?" for f in changed)  # column names from the fixed TRACKED_JOB_FIELDS
    merged = Job.from_row({**existing.to_dict(), **{f: getattr(fresh, f) for f in changed}})
    conn.execute(
        f"UPDATE jobs SET {clause}, content_hash = ?, content_changed_at = ? WHERE job_id = ?",
        (*[getattr(fresh, f) for f in changed], content_hash(merged), now, existing.job_id),
    )
    if fresh.source_job_id and not existing.source_job_id and fresh.source == existing.source:
        conn.execute("UPDATE jobs SET source_job_id = ? WHERE job_id = ? AND NOT EXISTS ("
                     "SELECT 1 FROM jobs WHERE source = ? AND source_job_id = ?)",
                     (fresh.source_job_id, existing.job_id, fresh.source, fresh.source_job_id))
    conn.commit()
    return changed


def mark_verified(conn: sqlite3.Connection, job_id: str, now: str) -> None:
    """The posting was seen again at its source during a refresh."""
    conn.execute("UPDATE jobs SET last_verified_at = ? WHERE job_id = ?", (now, job_id))
    conn.commit()


def set_job_eligibility(
    conn: sqlite3.Connection, job_id: str, *, role_family: str, location_class: str,
    reason: str, experience_months: float | None, pre_score: float | None,
) -> None:
    """Store the eligibility outcome and derived values for a job."""
    conn.execute(
        "UPDATE jobs SET role_family = ?, country_eligibility = ?, eligibility_reason = ?, "
        "experience_months = ?, pre_score = ? WHERE job_id = ?",
        (role_family, location_class, reason, experience_months, pre_score, job_id),
    )
    conn.commit()


def list_job_changes(conn: sqlite3.Connection, job_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT changed_at, field, old_value, new_value FROM job_changes WHERE job_id = ? ORDER BY id",
        (job_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def acquire_refresh_run(
    conn: sqlite3.Connection, trigger: str, now: datetime, lease_minutes: int = 3,
    max_run_minutes: int = 30,
) -> int | None:
    """Start a refresh run if none is active. Works across processes (scheduled task + web app).

    A 'running' row whose heartbeat is older than the lease belongs to a run that died
    (crash, app closed mid-refresh); it is marked 'interrupted' and a new run may start. A live
    run beats every ~30 s, so a short lease frees the lock within minutes of a crash. A run
    older than max_run_minutes is treated as stuck even if it still beats.
    Returns the new run id, or None if another run is active.
    """
    from datetime import timedelta
    cutoff = (now - timedelta(minutes=lease_minutes)).isoformat()
    too_old = (now - timedelta(minutes=max_run_minutes)).isoformat()
    stamp = now.isoformat()
    conn.commit()  # close any implicit transaction before taking the write lock
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            "UPDATE refresh_runs SET status = 'interrupted', finished_at = ?, "
            "error = CASE WHEN heartbeat_at < ? THEN 'no heartbeat; process stopped before finishing' "
            "ELSE 'ran longer than the maximum and was treated as stuck' END "
            "WHERE status = 'running' AND (heartbeat_at < ? OR started_at < ?)",
            (stamp, cutoff, cutoff, too_old),
        )
        busy = conn.execute("SELECT 1 FROM refresh_runs WHERE status = 'running'").fetchone()
        if busy:
            conn.execute("COMMIT")
            return None
        cur = conn.execute(
            "INSERT INTO refresh_runs (trigger, started_at, heartbeat_at, status) VALUES (?, ?, ?, 'running')",
            (trigger, stamp, stamp),
        )
        conn.execute("COMMIT")
        return int(cur.lastrowid)
    except Exception:
        conn.execute("ROLLBACK")
        raise


def heartbeat_refresh_run(conn: sqlite3.Connection, run_id: int, now: datetime) -> None:
    conn.execute("UPDATE refresh_runs SET heartbeat_at = ? WHERE id = ? AND status = 'running'",
                 (now.isoformat(), run_id))
    conn.commit()


def finish_refresh_run(
    conn: sqlite3.Connection, run_id: int, status: str, summary: str, error: str, now: datetime,
) -> None:
    conn.execute(
        "UPDATE refresh_runs SET status = ?, summary = ?, error = ?, finished_at = ?, heartbeat_at = ? "
        "WHERE id = ?",
        (status, summary, error[:2000], now.isoformat(), now.isoformat(), run_id),
    )
    conn.commit()


def list_refresh_runs(conn: sqlite3.Connection, limit: int = 10) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM refresh_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def record_source_attempt(
    conn: sqlite3.Connection, source: str, at: str, *, ok: bool, error: str = "",
) -> None:
    """Per-source refresh outcome: last attempt always; last success or last error."""
    conn.execute("INSERT OR IGNORE INTO sources (source) VALUES (?)", (source,))
    if ok:
        conn.execute("UPDATE sources SET last_attempt_at = ?, last_success_at = ?, last_error = '' "
                     "WHERE source = ?", (at, at, source))
    else:
        conn.execute("UPDATE sources SET last_attempt_at = ?, last_error = ? WHERE source = ?",
                     (at, error[:500], source))
    conn.commit()


def list_source_refresh_status(conn: sqlite3.Connection) -> dict[str, dict[str, str]]:
    rows = conn.execute(
        "SELECT source, last_attempt_at, last_success_at, last_error FROM sources").fetchall()
    return {r["source"]: {k: r[k] or "" for k in ("last_attempt_at", "last_success_at", "last_error")}
            for r in rows}


_VISIT_FIELDS = ("first_visited_at", "last_visited_at", "visit_count", "url")


def record_visit(conn: sqlite3.Connection, job_id: str, url: str, now: str) -> dict[str, Any]:
    """Record that the user opened this job's posting. Keeps first_visited_at, updates
    last_visited_at and adds one to visit_count. Touches only job_visits: never the job's
    status, status_log or application."""
    conn.execute(
        "INSERT INTO job_visits (job_id, first_visited_at, last_visited_at, visit_count, url) "
        "VALUES (?, ?, ?, 1, ?) "
        "ON CONFLICT(job_id) DO UPDATE SET last_visited_at = excluded.last_visited_at, "
        "visit_count = job_visits.visit_count + 1, url = excluded.url",
        (job_id, now, now, url),
    )
    conn.commit()
    visit = get_visit(conn, job_id)
    assert visit is not None
    return visit


def get_visit(conn: sqlite3.Connection, job_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT job_id, first_visited_at, last_visited_at, visit_count, url "
        "FROM job_visits WHERE job_id = ?", (job_id,)).fetchone()
    return dict(row) if row else None


def get_visits(conn: sqlite3.Connection, job_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Visits for several jobs in one query (no N+1)."""
    ids = list(dict.fromkeys(job_ids))[:500]
    if not ids:
        return {}
    placeholders = ", ".join("?" * len(ids))
    rows = conn.execute(
        "SELECT job_id, first_visited_at, last_visited_at, visit_count, url FROM job_visits "
        f"WHERE job_id IN ({placeholders})", tuple(ids)).fetchall()
    return {r["job_id"]: dict(r) for r in rows}


def save_job(conn: sqlite3.Connection, job_id: str, now: str) -> str:
    """Bookmark a job; saving again keeps the original saved_at. Touches only job_saves."""
    conn.execute("INSERT OR IGNORE INTO job_saves (job_id, saved_at) VALUES (?, ?)", (job_id, now))
    conn.commit()
    return conn.execute("SELECT saved_at FROM job_saves WHERE job_id = ?", (job_id,)).fetchone()[0]


def unsave_job(conn: sqlite3.Connection, job_id: str) -> None:
    conn.execute("DELETE FROM job_saves WHERE job_id = ?", (job_id,))
    conn.commit()


def get_saved_at(conn: sqlite3.Connection, job_id: str) -> str:
    row = conn.execute("SELECT saved_at FROM job_saves WHERE job_id = ?", (job_id,)).fetchone()
    return row[0] if row else ""


def recent_visits_and_saves(conn: sqlite3.Connection, limit: int = 12) -> list[dict[str, Any]]:
    """Latest visits and saves, newest first, for the activity feed."""
    rows = conn.execute(
        "SELECT * FROM ("
        " SELECT 'visit' AS kind, v.last_visited_at AS at, v.job_id, j.title, j.company, v.visit_count AS n"
        " FROM job_visits v JOIN jobs j ON j.job_id = v.job_id"
        " UNION ALL"
        " SELECT 'save' AS kind, s.saved_at AS at, s.job_id, j.title, j.company, 1 AS n"
        " FROM job_saves s JOIN jobs j ON j.job_id = s.job_id"
        ") ORDER BY at DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


# Experience buckets by the most a posting asks for. Jobs that state no years (entry level /
# junior, already accepted by eligibility) belong to every bucket.
EXPERIENCE_BUCKETS: dict[str, tuple[float, float]] = {"0-1": (0, 12), "1-2": (12, 24), "0-2": (0, 24)}
VISITED_FILTERS = ("yes", "no")
SAVED_FILTERS = ("yes", "no")


# Every sort ends with job_id so ties have one fixed order: pages never repeat or skip a job.
_SORTS = {
    "score": "(e.total_score IS NULL), COALESCE(e.total_score, j.pre_score, 0) DESC, j.posted_at DESC, j.job_id",
    "posted": "j.posted_at DESC, j.discovered_at DESC, j.job_id",
    "discovered": "j.discovered_at DESC, j.job_id",
    "company": "LOWER(j.company), j.posted_at DESC, j.job_id",
    "visited": "(v.last_visited_at IS NULL), v.last_visited_at DESC, j.posted_at DESC, j.job_id",
    "saved": "(sv.saved_at IS NULL), sv.saved_at DESC, j.posted_at DESC, j.job_id",
}

_LISTING_JOINS = (" LEFT JOIN evaluation e ON j.job_id = e.job_id"   # fixed text, no input
                  " LEFT JOIN job_visits v ON j.job_id = v.job_id"
                  " LEFT JOIN job_saves sv ON j.job_id = sv.job_id")


def _listing_where(
    *,
    status: str | None = None,
    band: str | None = None,
    source: str | None = None,
    query: str | None = None,
    include_inactive: bool = True,
    location_class: str | None = None,
    posted_since: str | None = None,
    role_family: str | None = None,
    experience: str | None = None,
    visited: str | None = None,
    saved: str | None = None,
    max_experience_months: float | None = None,
    exclude_statuses: tuple[str, ...] = (),
) -> tuple[str, list[Any]]:
    """WHERE clause + parameters shared by the job list and its breakdowns (one definition of
    what a filter means). Values are always parameters; only fixed text is concatenated."""
    clauses: list[str] = []
    params: list[Any] = []
    if exclude_statuses:
        clauses.append(f"j.status NOT IN ({', '.join('?' * len(exclude_statuses))})")
        params.extend(exclude_statuses)
    if max_experience_months is not None:
        clauses.append("(j.experience_months IS NULL OR j.experience_months <= ?)")
        params.append(max_experience_months)
    if role_family:
        clauses.append("j.role_family = ?")
        params.append(role_family)
    if experience in EXPERIENCE_BUCKETS:
        low, high = EXPERIENCE_BUCKETS[experience]
        lower = "j.experience_months > ?" if low else "j.experience_months >= ?"
        clauses.append(f"(j.experience_months IS NULL OR ({lower} AND j.experience_months <= ?))")
        params.extend([low, high])
    if visited == "yes":
        clauses.append("v.job_id IS NOT NULL")
    elif visited == "no":
        clauses.append("v.job_id IS NULL")
    if saved == "yes":
        clauses.append("sv.job_id IS NOT NULL")
    elif saved == "no":
        clauses.append("sv.job_id IS NULL")
    if status:
        clauses.append("j.status = ?")
        params.append(status)
    if location_class:
        clauses.append("j.country_eligibility = ?")
        params.append(location_class)
    if posted_since:
        clauses.append("j.posted_at != '' AND j.posted_at >= ?")
        params.append(posted_since)
    if band == "unscored":
        clauses.append("e.job_id IS NULL")
    elif band == "scored":
        clauses.append("e.job_id IS NOT NULL")
    elif band:
        clauses.append("e.fit_band = ?")
        params.append(band)
    if source:
        clauses.append("j.source = ?")
        params.append(source)
    if query:
        like = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        clauses.append(
            "(j.title LIKE ? ESCAPE '\\' OR j.company LIKE ? ESCAPE '\\' "
            "OR j.location LIKE ? ESCAPE '\\' OR j.key_skills LIKE ? ESCAPE '\\')"
        )
        params.extend([like] * 4)
    if not include_inactive and not status:
        clauses.append(f"j.status NOT IN ({', '.join('?' * len(HIDDEN_FROM_PRIMARY))})")
        params.extend(HIDDEN_FROM_PRIMARY)
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


def search_jobs_page(
    conn: sqlite3.Connection,
    *,
    new_since: str = "",
    sort: str = "score",
    limit: int = 25,
    offset: int = 0,
    **filters: Any,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Paged, SQL-sorted job search. Every filter combines with AND (see _listing_where).

    posted_since (UTC ISO) keeps only jobs with a known posting time at or after it, so jobs
    with unknown dates never appear in a date window. max_experience_months is a hard cap that
    applies to every view. Returns (rows, counts) where counts has total, new (discovered at or
    after new_since), visited and saved for the whole filtered set.

    Two steps keep it fast on a large table: counting and choosing the page's ids touch only the
    small columns (served by idx_jobs_listing), and full rows - with their long descriptions -
    are read for the page's jobs alone.
    """
    where, params = _listing_where(**filters)
    joins = _LISTING_JOINS
    counts = conn.execute(
        "SELECT COUNT(*), "
        "COALESCE(SUM(CASE WHEN ? != '' AND j.discovered_at >= ? THEN 1 ELSE 0 END), 0), "
        "COALESCE(SUM(CASE WHEN v.job_id IS NOT NULL THEN 1 ELSE 0 END), 0), "
        "COALESCE(SUM(CASE WHEN sv.job_id IS NOT NULL THEN 1 ELSE 0 END), 0) "
        f"FROM jobs j{joins}{where}",
        (new_since, new_since, *params),
    ).fetchone()
    totals = {"total": int(counts[0]), "new": int(counts[1]), "visited": int(counts[2]),
              "saved": int(counts[3])}
    if limit <= 0 or not totals["total"]:
        return [], totals
    order_by = _SORTS.get(sort, _SORTS["score"])  # fixed mapping; request text never reaches SQL
    ids = [r[0] for r in conn.execute(
        f"SELECT j.job_id FROM jobs j{joins}{where} ORDER BY {order_by} LIMIT ? OFFSET ?",
        (*params, limit, offset),
    )]
    if not ids:
        return [], totals
    placeholders = ", ".join("?" * len(ids))
    rows = conn.execute(
        "SELECT j.*, e.total_score, e.fit_band, e.hard_blockers, e.evaluated_at, "
        "v.first_visited_at, v.last_visited_at, COALESCE(v.visit_count, 0) AS visit_count, "
        "COALESCE(sv.saved_at, '') AS saved_at "
        f"FROM jobs j{joins} WHERE j.job_id IN ({placeholders})",
        ids,
    ).fetchall()
    by_id = {r["job_id"]: dict(r) for r in rows}
    return [by_id[i] for i in ids if i in by_id], totals


_BREAKDOWNS = (
    ("role", "COALESCE(NULLIF(j.role_family, ''), 'unclassified')"),
    ("source", "COALESCE(NULLIF(j.source, ''), 'unknown')"),
    ("location", "COALESCE(NULLIF(j.country_eligibility, ''), 'unclassified')"),
    ("experience", "CASE WHEN j.experience_months IS NULL THEN 'Not stated' "
                   "WHEN j.experience_months <= 12 THEN '0–1 years' ELSE '1–2 years' END"),
)


def listing_breakdown(conn: sqlite3.Connection, **filters: Any) -> dict[str, dict[str, int]]:
    """Counts of the filtered job set by role, source, location and experience asked, computed
    in SQL (GROUP BY over the covering index) instead of loading every row."""
    where, params = _listing_where(**filters)
    joins = _LISTING_JOINS
    out: dict[str, dict[str, int]] = {}
    for key, clause in _BREAKDOWNS:   # fixed expressions; no request text
        rows = conn.execute(
            f"SELECT {clause} AS k, COUNT(*) FROM jobs j{joins}{where} GROUP BY k", params,
        ).fetchall()
        out[key] = {r[0]: int(r[1]) for r in rows}
    return out


def count_unevaluated_jobs(conn: sqlite3.Connection, status: str | None = None) -> int:
    """How many jobs have no evaluation (a COUNT, instead of loading every row)."""
    clause = " AND j.status = ?" if status else ""
    return int(conn.execute(
        "SELECT COUNT(*) FROM jobs j LEFT JOIN evaluation e ON j.job_id = e.job_id "
        f"WHERE e.job_id IS NULL{clause}", (status,) if status else ()).fetchone()[0])


def list_stale_or_unevaluated_jobs(
    conn: sqlite3.Connection, status: str | None = None, limit: int = 50,
) -> list[Job]:
    """Jobs needing (re)scoring: never evaluated, or changed at the source since evaluation."""
    clause = " AND j.status = ?" if status else ""
    params: tuple[Any, ...] = (status, limit) if status else (limit,)
    rows = conn.execute(
        "SELECT j.* FROM jobs j LEFT JOIN evaluation e ON j.job_id = e.job_id "
        "WHERE (e.job_id IS NULL OR (j.content_changed_at != '' AND j.content_changed_at > e.evaluated_at "
        f"AND j.content_changed_at > j.discovered_at)){clause} "
        "ORDER BY j.discovered_at DESC LIMIT ?",
        params,
    ).fetchall()
    return [Job.from_row(dict(r)) for r in rows]


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

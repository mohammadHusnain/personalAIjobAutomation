"""Daily digest and weekly summary as markdown (PRD §7.1 report)."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path

from .db import count_by_status, list_ranked_jobs
from .models import FitBand, JobStatus
from .tracker import list_follow_ups

_OPEN_STATUSES = {JobStatus.New.value, JobStatus.Shortlisted.value}


def _cell(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ")


def _jobs_discovered_since(conn: sqlite3.Connection, start: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT job_id, company, title, location FROM jobs "
        "WHERE date(discovered_at, 'localtime') >= ? ORDER BY discovered_at DESC",
        (start,),
    ).fetchall()


def _status_changes_since(conn: sqlite3.Connection, start: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT s.job_id, s.from_status, s.to_status, s.at, j.company, j.title "
        "FROM status_log s INNER JOIN jobs j ON s.job_id = j.job_id "
        "WHERE date(s.at, 'localtime') >= ? ORDER BY s.id",
        (start,),
    ).fetchall()


def build_daily_report(conn: sqlite3.Connection, today: date | None = None) -> str:
    today = today or date.today()
    start = today.isoformat()
    lines = [f"# Daily Digest — {start}", ""]

    counts = count_by_status(conn)
    lines += ["## Pipeline", ""]
    if counts:
        lines += ["| Status | Jobs |", "|---|---|"]
        for status in JobStatus:
            if counts.get(status.value):
                lines.append(f"| {status.value} | {counts[status.value]} |")
    else:
        lines.append("No jobs in the database yet.")

    discovered = _jobs_discovered_since(conn, start)
    lines += ["", f"## Discovered today ({len(discovered)})", ""]
    for r in discovered[:15]:
        lines.append(f"- {_cell(r['company'])} — {_cell(r['title'])} ({_cell(r['location'])})")
    if len(discovered) > 15:
        lines.append(f"- …and {len(discovered) - 15} more")

    top = [(j, e) for j, e in list_ranked_jobs(conn, limit=100) if j.status in _OPEN_STATUSES][:10]
    lines += ["", "## Top open opportunities", ""]
    if top:
        lines += ["| Score | Band | Company | Title | Job ID |", "|---|---|---|---|---|"]
        for j, e in top:
            lines.append(
                f"| {e.total_score:.1f} | {e.fit_band} | {_cell(j.company)} | "
                f"{_cell(j.title)} | {j.job_id} |"
            )
    else:
        lines.append("None. Run `eval export` / `eval import` to score new jobs.")

    queue = conn.execute(
        "SELECT job_id, company, title FROM jobs WHERE status = ?",
        (JobStatus.Preparing.value,),
    ).fetchall()
    lines += ["", f"## Awaiting your approval ({len(queue)})", ""]
    for r in queue:
        lines.append(f"- {r['job_id']}: {_cell(r['company'])} — {_cell(r['title'])}")

    follow = list_follow_ups(conn, limit=50)
    lines += ["", f"## Follow-ups due ({len(follow)})", ""]
    for j in follow:
        lines.append(f"- {j.job_id}: {_cell(j.company)} — {_cell(j.title)}")

    changes = _status_changes_since(conn, start)
    lines += ["", f"## Status changes today ({len(changes)})", ""]
    for r in changes:
        lines.append(
            f"- {_cell(r['company'])} — {_cell(r['title'])}: "
            f"{r['from_status']} -> {r['to_status']}"
        )

    lines.append("")
    return "\n".join(lines)


def build_weekly_report(conn: sqlite3.Connection, today: date | None = None) -> str:
    today = today or date.today()
    start_date = today - timedelta(days=6)
    start = start_date.isoformat()
    lines = [f"# Weekly Summary — {start} to {today.isoformat()}", ""]

    discovered = len(_jobs_discovered_since(conn, start))
    evaluated = conn.execute(
        "SELECT COUNT(*) FROM evaluation WHERE date(evaluated_at, 'localtime') >= ?",
        (start,),
    ).fetchone()[0]

    changes = _status_changes_since(conn, start)
    reached: dict[str, int] = {}
    for r in changes:
        reached[r["to_status"]] = reached.get(r["to_status"], 0) + 1

    lines += [
        "## Funnel (this week)",
        "",
        "| Stage | Count |",
        "|---|---|",
        f"| Discovered | {discovered} |",
        f"| Evaluated | {evaluated} |",
    ]
    for status in [
        JobStatus.Shortlisted, JobStatus.Approved, JobStatus.Applied,
        JobStatus.SubmissionUnconfirmed, JobStatus.Interview,
        JobStatus.Offer, JobStatus.Rejected, JobStatus.Ineligible,
    ]:
        lines.append(f"| {status.value} | {reached.get(status.value, 0)} |")

    band_rows = conn.execute(
        "SELECT fit_band, COUNT(*) AS n FROM evaluation "
        "WHERE date(evaluated_at, 'localtime') >= ? GROUP BY fit_band",
        (start,),
    ).fetchall()
    bands = {r["fit_band"]: r["n"] for r in band_rows}
    lines += ["", "## Fit bands (evaluated this week)", "", "| Band | Jobs |", "|---|---|"]
    for band in FitBand:
        lines.append(f"| {band.value} | {bands.get(band.value, 0)} |")

    counts = count_by_status(conn)
    lines += ["", "## Current pipeline", ""]
    active = [
        JobStatus.Shortlisted, JobStatus.Preparing, JobStatus.Approved,
        JobStatus.Applied, JobStatus.FollowUpDue, JobStatus.Interview, JobStatus.Offer,
    ]
    for status in active:
        lines.append(f"- {status.value}: {counts.get(status.value, 0)}")

    lines.append("")
    return "\n".join(lines)


def write_report(text: str, reports_dir: Path, kind: str, today: date | None = None) -> Path:
    today = today or date.today()
    reports_dir.mkdir(parents=True, exist_ok=True)
    path = reports_dir / f"{kind}_{today.isoformat()}.md"
    path.write_text(text, encoding="utf-8")
    return path

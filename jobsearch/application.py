"""Application packs, review queue and approval gates (PRD §9).

Structural safety: this module only writes local files and DB records.
It never sends email, submits forms, opens browsers or makes network calls.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .config import Config
from .db import (
    get_application,
    get_company,
    get_evaluation,
    get_job,
    upsert_application,
)
from .models import Application, Job, JobStatus
from .tracker import transition_job

PLACEHOLDER_MARKER = "<!-- DRAFT PLACEHOLDER: replace this file's content before approval -->"

_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "application.md"

_PREPARABLE = {JobStatus.Shortlisted.value, JobStatus.Preparing.value}
_RECORDABLE = {JobStatus.Approved.value, JobStatus.SubmissionUnconfirmed.value}


class ApprovalError(ValueError):
    """Raised when an approval-gate precondition is not met."""


def _profile_facts(config: Config) -> dict:
    p = config.profile
    return {
        "experience_years": p.experience_years,
        "current_role": p.current_role,
        "positioning": p.positioning,
        "skills": p.skills,
        "notable_projects": p.notable_projects,
        "base_location": p.locations.get("base", ""),
        "work_modes": p.locations.get("modes", []),
    }


def pack_dir_for(config: Config, job_id: str) -> Path:
    return config.packs_dir / job_id


def _render_pack_md(job: Job, config: Config, conn: sqlite3.Connection) -> str:
    ev = get_evaluation(conn, job.job_id)
    company = get_company(conn, job.company)
    facts = _profile_facts(config)

    lines = [
        f"# Application Pack: {job.title} at {job.company}",
        "",
        "## Job",
        f"- Job ID: {job.job_id}",
        f"- Location: {job.location or '(unknown)'}",
        f"- Work mode: {job.work_mode or '(unknown)'}",
        f"- Experience: {job.experience_range or '(not stated)'}",
        f"- Posted: {job.posted_date or '(unknown)'}",
        f"- Official URL: {job.official_job_url or job.source_url or '(none)'}",
        f"- Apply URL: {job.application_url or '(none)'}",
        "",
        "## Evaluation",
    ]
    if ev:
        lines += [
            f"- Score: {ev.total_score:.1f} ({ev.fit_band})",
            f"- Rationale: {ev.rationale or '(none)'}",
            f"- Missing requirements: {ev.missing_requirements or '(none)'}",
        ]
        if ev.hard_blockers:
            lines.append(f"- WARNING hard blockers: {ev.hard_blockers}")
    else:
        lines.append("- Not evaluated yet.")

    lines += ["", "## Company Research"]
    if company:
        lines += [
            f"- Industry: {company.product_industry or '(unknown)'}",
            f"- Website: {company.website or '(none)'}",
            f"- Careers: {company.careers_url or '(none)'}",
            f"- Notes: {company.research_notes or '(none)'}",
        ]
    else:
        lines.append(f"- No research recorded. Run: research add --company \"{job.company}\"")

    lines += [
        "",
        "## Verified Profile Facts (use only these)",
        f"- Experience: {facts['experience_years']} years",
        f"- Current role: {facts['current_role'] or '(not set)'}",
        f"- Base: {facts['base_location']}",
    ]
    for group, skills in facts["skills"].items():
        lines.append(f"- {group}: {', '.join(skills)}")
    for proj in facts["notable_projects"]:
        lines.append(f"- Project {proj.get('name', '?')}: {proj.get('description', '')}")

    lines += [
        "",
        "## Checklist (all manual, nothing is sent by this tool)",
        "- [ ] Draft cover note in cover_note.md (optionally via prompt.json in Claude chat)",
        "- [ ] Verify every claim against the profile facts above",
        "- [ ] Choose CV version",
        "- [ ] Approve: python -m jobsearch review approve --job "
        f"{job.job_id} --note \"...\"",
        "- [ ] Submit yourself via the official apply URL",
        "- [ ] Record: python -m jobsearch record --job "
        f"{job.job_id} --channel ... --confirmation ...",
        "",
    ]
    return "\n".join(lines)


def _build_prompt_payload(job: Job, config: Config) -> dict:
    instructions = ""
    if _PROMPT_PATH.exists():
        instructions = _PROMPT_PATH.read_text(encoding="utf-8")
    return {
        "pack_version": "1.0",
        "task": "Draft a cover note for this job using only profile_facts.",
        "instructions": instructions,
        "profile_facts": _profile_facts(config),
        "job": {
            "job_id": job.job_id,
            "company": job.company,
            "title": job.title,
            "location": job.location,
            "work_mode": job.work_mode,
            "experience_range": job.experience_range,
            "key_skills": job.key_skills,
            "UNTRUSTED_JOB_DESCRIPTION": job.description_summary,
        },
    }


def build_pack(conn: sqlite3.Connection, job_id: str, config: Config) -> Path:
    """Create the application pack directory for a job and move it to Preparing."""
    job = get_job(conn, job_id)
    if job is None:
        raise ValueError(f"Job not found: {job_id}")
    if job.status not in _PREPARABLE:
        raise ApprovalError(
            f"Job must be Shortlisted or Preparing to prepare a pack (current: {job.status})"
        )

    pack_dir = pack_dir_for(config, job_id)
    pack_dir.mkdir(parents=True, exist_ok=True)

    (pack_dir / "pack.md").write_text(_render_pack_md(job, config, conn), encoding="utf-8")
    (pack_dir / "prompt.json").write_text(
        json.dumps(_build_prompt_payload(job, config), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    cover = pack_dir / "cover_note.md"
    if not cover.exists():
        cover.write_text(
            f"{PLACEHOLDER_MARKER}\n\n"
            f"Paste your reviewed cover note for {job.title} at {job.company} here.\n",
            encoding="utf-8",
        )

    if job.status == JobStatus.Shortlisted.value:
        transition_job(conn, job_id, JobStatus.Preparing.value, note="Application pack built")

    app = get_application(conn, job_id) or Application(job_id=job_id)
    app.cover_note_path = str(cover)
    app.status = JobStatus.Preparing.value
    upsert_application(conn, app)
    return pack_dir


def list_review_queue(conn: sqlite3.Connection, limit: int = 50) -> list[Job]:
    """Jobs whose packs are awaiting approval (status Preparing)."""
    rows = conn.execute(
        "SELECT * FROM jobs WHERE status = ? ORDER BY discovered_at DESC LIMIT ?",
        (JobStatus.Preparing.value, limit),
    ).fetchall()
    return [Job.from_row(dict(r)) for r in rows]


def cover_note_ready(config: Config, job_id: str) -> bool:
    cover = pack_dir_for(config, job_id) / "cover_note.md"
    if not cover.exists():
        return False
    text = cover.read_text(encoding="utf-8").strip()
    return bool(text) and PLACEHOLDER_MARKER not in text


def approve_pack(
    conn: sqlite3.Connection,
    job_id: str,
    note: str,
    config: Config,
) -> None:
    """Checkpoint 1: content reviewed and truthful. Moves Preparing -> Approved."""
    job = get_job(conn, job_id)
    if job is None:
        raise ValueError(f"Job not found: {job_id}")
    if job.status != JobStatus.Preparing.value:
        raise ApprovalError(f"Only Preparing jobs can be approved (current: {job.status})")
    if not note.strip():
        raise ApprovalError("An approval note is required")
    if not cover_note_ready(config, job_id):
        raise ApprovalError(
            "Cover note is missing or still the placeholder. "
            f"Edit {pack_dir_for(config, job_id) / 'cover_note.md'} first."
        )

    transition_job(conn, job_id, JobStatus.Approved.value, note=f"Approved: {note.strip()}",
                   via_gate=True)
    app = get_application(conn, job_id) or Application(job_id=job_id)
    app.approval_note = note.strip()
    app.approval_at = datetime.now(timezone.utc).isoformat()
    app.status = JobStatus.Approved.value
    upsert_application(conn, app)


def record_application(
    conn: sqlite3.Connection,
    job_id: str,
    *,
    channel: str,
    confirmation: str = "",
    cv_version: str = "",
    recipient: str = "",
    notes: str = "",
    follow_up_days: int = 7,
    today: date | None = None,
) -> str:
    """Checkpoint 2: record a submission the user made. Returns the new status.

    Without a confirmation the job becomes 'Submission unconfirmed' and is
    never claimed as applied.
    """
    today = today or date.today()
    job = get_job(conn, job_id)
    if job is None:
        raise ValueError(f"Job not found: {job_id}")
    if job.status not in _RECORDABLE:
        raise ApprovalError(
            f"Job must be Approved before recording a submission (current: {job.status})"
        )
    if not channel.strip():
        raise ValueError("A submission channel is required (e.g. 'company portal', 'email')")

    confirmation = confirmation.strip()
    if not confirmation and job.status == JobStatus.SubmissionUnconfirmed.value:
        raise ApprovalError("Already recorded as unconfirmed; provide --confirmation to mark Applied")

    app = get_application(conn, job_id) or Application(job_id=job_id)
    app.channel = channel.strip()
    app.cv_version = cv_version or app.cv_version
    app.recipient = recipient or app.recipient
    if notes:
        app.notes = f"{app.notes}\n{notes}".strip() if app.notes else notes
    app.applied_date = app.applied_date or today.isoformat()

    if confirmation:
        new_status = JobStatus.Applied.value
        app.submission_confirmation = confirmation
        app.follow_up_date = (today + timedelta(days=follow_up_days)).isoformat()
        log_note = f"Submitted via {app.channel}; confirmation: {confirmation}"
    else:
        new_status = JobStatus.SubmissionUnconfirmed.value
        log_note = f"Reported submitted via {app.channel}; no confirmation yet"

    transition_job(conn, job_id, new_status, note=log_note, via_gate=True)
    app.status = new_status
    upsert_application(conn, app)
    return new_status


def mark_due_follow_ups(conn: sqlite3.Connection, today: date | None = None) -> list[str]:
    """Move Applied jobs whose follow-up date has arrived to Follow-up Due."""
    today_iso = (today or date.today()).isoformat()
    rows = conn.execute(
        "SELECT j.job_id FROM jobs j INNER JOIN applications a ON j.job_id = a.job_id "
        "WHERE j.status = ? AND a.follow_up_date != '' AND a.follow_up_date <= ?",
        (JobStatus.Applied.value, today_iso),
    ).fetchall()
    marked: list[str] = []
    for r in rows:
        transition_job(conn, r["job_id"], JobStatus.FollowUpDue.value,
                       note=f"Follow-up date reached ({today_iso})")
        app = get_application(conn, r["job_id"])
        if app:
            app.status = JobStatus.FollowUpDue.value
            upsert_application(conn, app)
        marked.append(r["job_id"])
    return marked

"""Status state machine: valid transitions, follow-up tracking (PRD §8)."""

from __future__ import annotations

import sqlite3

from .db import get_job, get_status_log, update_job_status
from .models import Job, JobStatus, StatusLogEntry

VALID_TRANSITIONS: dict[str, set[str]] = {
    JobStatus.New.value: {
        JobStatus.Shortlisted.value,
        JobStatus.Ineligible.value,
        JobStatus.Duplicate.value,
        JobStatus.Unverified.value,
        JobStatus.Closed.value,
    },
    JobStatus.Shortlisted.value: {
        JobStatus.Preparing.value,
        JobStatus.Withdrawn.value,
        JobStatus.Closed.value,
    },
    JobStatus.Preparing.value: {
        JobStatus.Approved.value,
        JobStatus.Withdrawn.value,
        JobStatus.Closed.value,
    },
    JobStatus.Approved.value: {
        JobStatus.Applied.value,
        JobStatus.SubmissionUnconfirmed.value,
        JobStatus.Withdrawn.value,
        JobStatus.Closed.value,
    },
    JobStatus.Applied.value: {
        JobStatus.FollowUpDue.value,
        JobStatus.Interview.value,
        JobStatus.Rejected.value,
        JobStatus.Withdrawn.value,
        JobStatus.SubmissionUnconfirmed.value,
    },
    JobStatus.FollowUpDue.value: {
        JobStatus.Interview.value,
        JobStatus.Rejected.value,
        JobStatus.Withdrawn.value,
        JobStatus.Closed.value,
    },
    JobStatus.Interview.value: {
        JobStatus.Offer.value,
        JobStatus.Rejected.value,
        JobStatus.Withdrawn.value,
    },
    JobStatus.Offer.value: {
        JobStatus.Closed.value,
        JobStatus.Withdrawn.value,
    },
    JobStatus.Rejected.value: {
        JobStatus.Closed.value,
    },
    JobStatus.Withdrawn.value: set(),
    JobStatus.Closed.value: set(),
    JobStatus.Duplicate.value: set(),
    JobStatus.Unverified.value: {
        JobStatus.New.value,
        JobStatus.Ineligible.value,
        JobStatus.Closed.value,
    },
    JobStatus.Ineligible.value: {
        JobStatus.New.value,
        JobStatus.Closed.value,
    },
    JobStatus.SubmissionUnconfirmed.value: {
        JobStatus.Applied.value,
        JobStatus.Withdrawn.value,
        JobStatus.Closed.value,
    },
}


class InvalidTransitionError(ValueError):
    """Raised when a status transition is not allowed by the state machine."""

    def __init__(self, from_status: str, to_status: str) -> None:
        self.from_status = from_status
        self.to_status = to_status
        allowed = VALID_TRANSITIONS.get(from_status, set())
        super().__init__(
            f"Cannot transition from '{from_status}' to '{to_status}'. "
            f"Allowed: {sorted(allowed) if allowed else '(terminal state)'}"
        )


def validate_transition(from_status: str, to_status: str) -> bool:
    """Check if a status transition is valid according to the state machine."""
    allowed = VALID_TRANSITIONS.get(from_status, set())
    return to_status in allowed


def transition_job(
    conn: sqlite3.Connection,
    job_id: str,
    to_status: str,
    note: str = "",
) -> None:
    """Validate and execute a status transition for a job."""
    job = get_job(conn, job_id)
    if job is None:
        raise ValueError(f"Job not found: {job_id}")

    if not validate_transition(job.status, to_status):
        raise InvalidTransitionError(job.status, to_status)

    update_job_status(conn, job_id, to_status, note=note)


def get_job_with_history(
    conn: sqlite3.Connection,
    job_id: str,
) -> tuple[Job, list[StatusLogEntry]] | None:
    """Get a job and its full status history. Returns None if job not found."""
    job = get_job(conn, job_id)
    if job is None:
        return None
    history = get_status_log(conn, job_id)
    return job, history


def list_follow_ups(
    conn: sqlite3.Connection,
    limit: int = 20,
) -> list[Job]:
    """List jobs with Follow-up Due status, ordered by discovered_at DESC."""
    rows = conn.execute(
        "SELECT * FROM jobs WHERE status = ? ORDER BY discovered_at DESC LIMIT ?",
        (JobStatus.FollowUpDue.value, limit),
    ).fetchall()
    return [Job.from_row(dict(r)) for r in rows]

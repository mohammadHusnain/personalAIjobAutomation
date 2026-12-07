"""Domain dataclasses and enums for the job search system (PRD §11.2)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class JobStatus(str, Enum):
    New = "New"
    Shortlisted = "Shortlisted"
    Preparing = "Preparing"
    Approved = "Approved"
    Applied = "Applied"
    FollowUpDue = "Follow-up Due"
    Interview = "Interview"
    Rejected = "Rejected"
    Offer = "Offer"
    Withdrawn = "Withdrawn"
    Closed = "Closed"
    Duplicate = "Duplicate"
    Unverified = "Unverified"
    Ineligible = "Ineligible"
    SubmissionUnconfirmed = "Submission unconfirmed"


class FitBand(str, Enum):
    HIGH = "High priority"
    REVIEW = "Worth reviewing"
    LOW = "Low priority"
    SKIP = "Do not prioritize"


@dataclass
class Job:
    job_id: str
    dedup_key: str
    company: str
    title: str
    role_family: str = ""
    location: str = ""
    work_mode: str = ""
    country_eligibility: str = ""
    experience_range: str = ""
    key_skills: str = ""
    salary: str = ""
    posted_date: str = ""
    discovered_at: str = ""
    source: str = ""
    source_url: str = ""
    official_job_url: str = ""
    application_url: str = ""
    description_summary: str = ""
    status: str = JobStatus.New.value
    # Schema v2 (refresh foundation). discovered_at above is the first-discovered time.
    source_job_id: str = ""
    canonical_url: str = ""
    posted_at: str = ""            # UTC ISO; date-only postings = 00:00 local on that date
    posted_precision: str = ""     # datetime | date | unknown
    last_verified_at: str = ""     # last time a refresh saw this posting at its source
    content_hash: str = ""
    content_changed_at: str = ""
    experience_months: float | None = None
    eligibility_reason: str = ""
    pre_score: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> Job:
        return cls(**{k: v for k, v in row.items() if k in cls.__dataclass_fields__})


# Fields compared between refreshes; a change updates the job and is logged in job_changes.
TRACKED_JOB_FIELDS: tuple[str, ...] = (
    "title", "company", "location", "work_mode", "experience_range", "salary", "key_skills",
    "posted_at", "posted_precision", "official_job_url", "application_url", "description_summary",
)


@dataclass
class JobSource:
    job_id: str
    source: str
    source_url: str
    discovered_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> JobSource:
        return cls(**{k: v for k, v in row.items() if k in cls.__dataclass_fields__})


@dataclass
class Evaluation:
    job_id: str
    role_fit: float = 0.0
    experience_fit: float = 0.0
    technical_fit: float = 0.0
    location_fit: float = 0.0
    seniority_fit: float = 0.0
    freshness_evidence: float = 0.0
    company_quality: float = 0.0
    total_score: float = 0.0
    pre_score: float = 0.0
    fit_band: str = ""
    hard_blockers: str = ""
    missing_requirements: str = ""
    rationale: str = ""
    next_action: str = ""
    evaluated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> Evaluation:
        return cls(**{k: v for k, v in row.items() if k in cls.__dataclass_fields__})


@dataclass
class Application:
    job_id: str
    applied_date: str = ""
    channel: str = ""
    cv_version: str = ""
    cover_note_path: str = ""
    recipient: str = ""
    approval_note: str = ""
    approval_at: str = ""
    submission_confirmation: str = ""
    status: str = ""
    follow_up_date: str = ""
    response: str = ""
    outcome: str = ""
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> Application:
        return cls(**{k: v for k, v in row.items() if k in cls.__dataclass_fields__})


@dataclass
class Company:
    company: str
    website: str = ""
    careers_url: str = ""
    ats_type: str = ""
    location: str = ""
    product_industry: str = ""
    careers_checked_date: str = ""
    public_contact: str = ""
    contact_source: str = ""
    research_notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> Company:
        return cls(**{k: v for k, v in row.items() if k in cls.__dataclass_fields__})


@dataclass
class StatusLogEntry:
    job_id: str
    from_status: str
    to_status: str
    at: str
    note: str = ""
    id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("id", None)
        return d

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> StatusLogEntry:
        return cls(**{k: v for k, v in row.items() if k in cls.__dataclass_fields__})

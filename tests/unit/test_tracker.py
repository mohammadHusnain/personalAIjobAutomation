"""Tests for status tracker: state machine, transitions, follow-ups."""

from __future__ import annotations

import pytest

from jobsearch.db import get_job, get_status_log, insert_job
from jobsearch.models import Job, JobStatus
from jobsearch.tracker import (
    GATED_STATUSES,
    GatedTransitionError,
    InvalidTransitionError,
    VALID_TRANSITIONS,
    canonical_status,
    get_job_with_history,
    list_follow_ups,
    transition_job,
    validate_transition,
)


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
# VALID_TRANSITIONS map
# ---------------------------------------------------------------------------

class TestValidTransitionsMap:
    def test_all_statuses_have_entry(self):
        for status in JobStatus:
            assert status.value in VALID_TRANSITIONS, f"Missing: {status.value}"

    def test_terminal_states_have_no_outgoing(self):
        for terminal in [JobStatus.Withdrawn, JobStatus.Closed, JobStatus.Duplicate]:
            assert VALID_TRANSITIONS[terminal.value] == set(), (
                f"{terminal.value} should be terminal"
            )

    def test_main_path_valid(self):
        path = [
            "New", "Shortlisted", "Preparing", "Approved",
            "Applied", "Follow-up Due", "Interview", "Offer", "Closed",
        ]
        for i in range(len(path) - 1):
            assert validate_transition(path[i], path[i + 1]), (
                f"{path[i]} -> {path[i + 1]} should be valid"
            )

    def test_new_to_shortlisted(self):
        assert validate_transition("New", "Shortlisted") is True

    def test_new_to_ineligible(self):
        assert validate_transition("New", "Ineligible") is True

    def test_new_to_duplicate(self):
        assert validate_transition("New", "Duplicate") is True

    def test_applied_to_interview(self):
        assert validate_transition("Applied", "Interview") is True

    def test_interview_to_offer(self):
        assert validate_transition("Interview", "Offer") is True

    def test_interview_to_rejected(self):
        assert validate_transition("Interview", "Rejected") is True

    def test_ineligible_to_new(self):
        assert validate_transition("Ineligible", "New") is True

    def test_submission_unconfirmed_to_applied(self):
        assert validate_transition("Submission unconfirmed", "Applied") is True


# ---------------------------------------------------------------------------
# validate_transition — invalid paths
# ---------------------------------------------------------------------------

class TestValidateTransitionInvalid:
    def test_new_to_applied_invalid(self):
        assert validate_transition("New", "Applied") is False

    def test_new_to_interview_invalid(self):
        assert validate_transition("New", "Interview") is False

    def test_closed_to_anything_invalid(self):
        for status in JobStatus:
            assert validate_transition("Closed", status.value) is False

    def test_withdrawn_to_anything_invalid(self):
        for status in JobStatus:
            assert validate_transition("Withdrawn", status.value) is False

    def test_duplicate_to_anything_invalid(self):
        for status in JobStatus:
            assert validate_transition("Duplicate", status.value) is False

    def test_applied_to_shortlisted_invalid(self):
        assert validate_transition("Applied", "Shortlisted") is False

    def test_unknown_from_status(self):
        assert validate_transition("FakeStatus", "New") is False


# ---------------------------------------------------------------------------
# transition_job
# ---------------------------------------------------------------------------

class TestTransitionJob:
    def test_valid_transition_updates_status(self, tmp_db):
        insert_job(tmp_db, _make_job())
        transition_job(tmp_db, "j1", "Shortlisted")
        job = get_job(tmp_db, "j1")
        assert job.status == "Shortlisted"

    def test_invalid_transition_raises(self, tmp_db):
        insert_job(tmp_db, _make_job())
        with pytest.raises(InvalidTransitionError) as exc_info:
            transition_job(tmp_db, "j1", "Applied")
        assert "New" in str(exc_info.value)
        assert "Applied" in str(exc_info.value)

    def test_invalid_transition_preserves_status(self, tmp_db):
        insert_job(tmp_db, _make_job())
        with pytest.raises(InvalidTransitionError):
            transition_job(tmp_db, "j1", "Interview")
        job = get_job(tmp_db, "j1")
        assert job.status == "New"

    def test_creates_log_entry(self, tmp_db):
        insert_job(tmp_db, _make_job())
        transition_job(tmp_db, "j1", "Shortlisted", note="good fit")
        log = get_status_log(tmp_db, "j1")
        assert len(log) == 1
        assert log[0].from_status == "New"
        assert log[0].to_status == "Shortlisted"
        assert log[0].note == "good fit"

    def test_nonexistent_job_raises(self, tmp_db):
        with pytest.raises(ValueError, match="Job not found"):
            transition_job(tmp_db, "nope", "Shortlisted")

    def test_multi_step_transition(self, tmp_db):
        insert_job(tmp_db, _make_job())
        transition_job(tmp_db, "j1", "Shortlisted")
        transition_job(tmp_db, "j1", "Preparing")
        transition_job(tmp_db, "j1", "Approved", via_gate=True)
        job = get_job(tmp_db, "j1")
        assert job.status == "Approved"
        log = get_status_log(tmp_db, "j1")
        assert len(log) == 3

    def test_error_has_allowed_list(self, tmp_db):
        insert_job(tmp_db, _make_job())
        with pytest.raises(InvalidTransitionError) as exc_info:
            transition_job(tmp_db, "j1", "Offer")
        assert "Allowed:" in str(exc_info.value)


# ---------------------------------------------------------------------------
# Approval gates cannot be bypassed through manual transitions
# ---------------------------------------------------------------------------

class TestGatedTransitions:
    def _to(self, conn, status):
        insert_job(conn, _make_job())
        path = {"Preparing": ["Shortlisted", "Preparing"]}[status]
        for s in path:
            transition_job(conn, "j1", s)

    @pytest.mark.parametrize("target", ["Approved"])
    def test_manual_approve_blocked(self, tmp_db, target):
        self._to(tmp_db, "Preparing")
        with pytest.raises(GatedTransitionError, match="review approve"):
            transition_job(tmp_db, "j1", target)
        assert get_job(tmp_db, "j1").status == "Preparing"
        assert len(get_status_log(tmp_db, "j1")) == 2

    @pytest.mark.parametrize("target", ["Applied", "Submission unconfirmed"])
    def test_manual_applied_blocked(self, tmp_db, target):
        self._to(tmp_db, "Preparing")
        transition_job(tmp_db, "j1", "Approved", via_gate=True)
        with pytest.raises(GatedTransitionError, match="record"):
            transition_job(tmp_db, "j1", target)
        assert get_job(tmp_db, "j1").status == "Approved"

    def test_gated_statuses_set(self):
        assert GATED_STATUSES == {"Approved", "Applied", "Submission unconfirmed"}

    def test_invalid_transition_reported_before_gate(self, tmp_db):
        insert_job(tmp_db, _make_job())
        with pytest.raises(InvalidTransitionError):
            transition_job(tmp_db, "j1", "Applied")

    def test_ungated_targets_still_free(self, tmp_db):
        self._to(tmp_db, "Preparing")
        transition_job(tmp_db, "j1", "Withdrawn")
        assert get_job(tmp_db, "j1").status == "Withdrawn"


class TestCanonicalStatus:
    @pytest.mark.parametrize("raw,expected", [
        ("shortlisted", "Shortlisted"),
        ("  NEW ", "New"),
        ("follow-up due", "Follow-up Due"),
        ("FollowUpDue", "Follow-up Due"),
        ("submission unconfirmed", "Submission unconfirmed"),
    ])
    def test_matches(self, raw, expected):
        assert canonical_status(raw) == expected

    def test_unknown(self):
        assert canonical_status("Hired") is None


# ---------------------------------------------------------------------------
# get_job_with_history
# ---------------------------------------------------------------------------

class TestGetJobWithHistory:
    def test_returns_job_and_history(self, tmp_db):
        insert_job(tmp_db, _make_job())
        transition_job(tmp_db, "j1", "Shortlisted")
        result = get_job_with_history(tmp_db, "j1")
        assert result is not None
        job, history = result
        assert job.status == "Shortlisted"
        assert len(history) == 1

    def test_nonexistent_returns_none(self, tmp_db):
        assert get_job_with_history(tmp_db, "nope") is None

    def test_no_history(self, tmp_db):
        insert_job(tmp_db, _make_job())
        job, history = get_job_with_history(tmp_db, "j1")
        assert job.status == "New"
        assert history == []


# ---------------------------------------------------------------------------
# list_follow_ups
# ---------------------------------------------------------------------------

class TestListFollowUps:
    def test_empty(self, tmp_db):
        assert list_follow_ups(tmp_db) == []

    def test_returns_follow_up_due_jobs(self, tmp_db):
        insert_job(tmp_db, _make_job(job_id="j1", dedup_key="k1"))
        insert_job(tmp_db, _make_job(job_id="j2", dedup_key="k2"))
        # Move j1 through the pipeline to Follow-up Due
        transition_job(tmp_db, "j1", "Shortlisted")
        transition_job(tmp_db, "j1", "Preparing")
        transition_job(tmp_db, "j1", "Approved", via_gate=True)
        transition_job(tmp_db, "j1", "Applied", via_gate=True)
        transition_job(tmp_db, "j1", "Follow-up Due")
        # j2 stays New
        follow_ups = list_follow_ups(tmp_db)
        assert len(follow_ups) == 1
        assert follow_ups[0].job_id == "j1"

    def test_excludes_other_statuses(self, tmp_db):
        insert_job(tmp_db, _make_job(job_id="j1", dedup_key="k1"))
        transition_job(tmp_db, "j1", "Shortlisted")
        assert list_follow_ups(tmp_db) == []

    def test_limit(self, tmp_db):
        for i in range(5):
            jid = f"j{i}"
            insert_job(tmp_db, _make_job(job_id=jid, dedup_key=f"k{i}"))
            transition_job(tmp_db, jid, "Shortlisted")
            transition_job(tmp_db, jid, "Preparing")
            transition_job(tmp_db, jid, "Approved", via_gate=True)
            transition_job(tmp_db, jid, "Applied", via_gate=True)
            transition_job(tmp_db, jid, "Follow-up Due")
        assert len(list_follow_ups(tmp_db, limit=3)) == 3

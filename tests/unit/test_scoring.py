"""Tests for deterministic scoring: hard blockers, pre-score, bands, weighted total."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from jobsearch.config import ScoringWeights
from jobsearch.models import FitBand, Job
from jobsearch.scoring import (
    assign_band,
    check_hard_blockers,
    compute_pre_score,
    compute_weighted_total,
)


def _make_job(**kw) -> Job:
    defaults = {
        "job_id": "j1",
        "dedup_key": "test|dev|lahore",
        "company": "TestCo",
        "title": "Software Engineer",
        "location": "Lahore",
        "status": "New",
    }
    defaults.update(kw)
    return Job(**defaults)


def _make_config(
    experience_months_max: int = 24,
    positioning: list[str] | None = None,
    skills: dict | None = None,
    base: str = "Lahore, Pakistan",
    location_priority: list[str] | None = None,
    bands: dict | None = None,
) -> MagicMock:
    cfg = MagicMock()
    cfg.profile.positioning = positioning or [
        "Software Engineer", "Full-Stack Engineer", "Frontend Engineer",
    ]
    cfg.profile.skills = skills or {
        "frontend": ["React", "Next.js", "TypeScript"],
        "backend": ["Node.js", "Express", "MongoDB"],
    }
    cfg.profile.locations = {"base": base}
    cfg.settings.filters = {
        "experience_months_max": experience_months_max,
        "location_priority": location_priority or ["Lahore", "Islamabad", "Karachi", "Rawalpindi"],
    }
    cfg.settings.bands = bands or {"high": 80, "review": 65, "low": 50}
    return cfg


# ---------------------------------------------------------------------------
# check_hard_blockers
# ---------------------------------------------------------------------------

class TestCheckHardBlockers:
    def test_entry_level_no_block(self):
        job = _make_job(experience_range="0-1 years", title="Junior Developer")
        blockers = check_hard_blockers(job, _make_config())
        assert blockers == []

    def test_three_plus_years_blocked(self):
        job = _make_job(experience_range="3-5 years")
        blockers = check_hard_blockers(job, _make_config())
        assert len(blockers) == 1
        assert "3yr" in blockers[0] or "experience" in blockers[0]

    def test_two_years_not_blocked(self):
        job = _make_job(experience_range="1-2 years")
        blockers = check_hard_blockers(job, _make_config())
        assert blockers == []

    def test_exactly_two_years_not_blocked(self):
        job = _make_job(experience_range="2 years")
        blockers = check_hard_blockers(job, _make_config())
        assert blockers == []

    def test_two_plus_years_not_blocked(self):
        job = _make_job(experience_range="2+ years")
        blockers = check_hard_blockers(job, _make_config())
        assert blockers == []

    def test_unstated_no_block(self):
        job = _make_job(experience_range="", description_summary="Great opportunity")
        blockers = check_hard_blockers(job, _make_config())
        assert blockers == []

    def test_description_caught(self):
        job = _make_job(
            experience_range="",
            description_summary="Must have 5 years of experience in React",
        )
        blockers = check_hard_blockers(job, _make_config())
        assert len(blockers) == 1

    def test_title_caught(self):
        job = _make_job(title="Senior Developer (4+ yrs)")
        blockers = check_hard_blockers(job, _make_config())
        assert len(blockers) == 1

    def test_multiple_values_takes_max(self):
        job = _make_job(experience_range="1-3 years to 5 years")
        blockers = check_hard_blockers(job, _make_config())
        assert len(blockers) == 1

    def test_custom_config_max_months(self):
        job = _make_job(experience_range="2-3 years")
        cfg = _make_config(experience_months_max=12)
        blockers = check_hard_blockers(job, cfg)
        assert len(blockers) == 1

    def test_five_years_blocked(self):
        job = _make_job(experience_range="5+ years")
        blockers = check_hard_blockers(job, _make_config())
        assert len(blockers) == 1
        assert "5yr" in blockers[0]


# ---------------------------------------------------------------------------
# compute_pre_score
# ---------------------------------------------------------------------------

class TestComputePreScore:
    def test_perfect_match_high(self):
        job = _make_job(
            title="Junior Software Engineer",
            location="Lahore",
            key_skills="React, Next.js, Node.js, TypeScript, Express, MongoDB",
            experience_range="0-1 years",
            description_summary="Entry-level full-stack engineer position",
            posted_date="2026-12-03",
        )
        score = compute_pre_score(job, _make_config())
        assert score >= 70

    def test_no_match_low(self):
        job = _make_job(
            title="Mechanical Engineer",
            location="Berlin, Germany",
            key_skills="CAD, SolidWorks",
            experience_range="5-7 years",
            description_summary="Design mechanical components",
        )
        score = compute_pre_score(job, _make_config())
        assert score < 30

    def test_partial_middle(self):
        job = _make_job(
            title="Python Developer",
            location="Islamabad",
            key_skills="Python, Django",
            experience_range="1-2 years",
        )
        score = compute_pre_score(job, _make_config())
        assert 20 < score < 80

    def test_lahore_highest_location(self):
        job_lahore = _make_job(title="Dev", location="Lahore")
        job_isb = _make_job(title="Dev", location="Islamabad")
        s1 = compute_pre_score(job_lahore, _make_config())
        s2 = compute_pre_score(job_isb, _make_config())
        assert s1 > s2

    def test_remote_location(self):
        job = _make_job(title="Dev", location="Remote")
        score = compute_pre_score(job, _make_config())
        assert score > 0

    def test_entry_level_boosts(self):
        job_entry = _make_job(title="Junior Developer", experience_range="entry-level")
        job_mid = _make_job(title="Developer", experience_range="3 years")
        s1 = compute_pre_score(job_entry, _make_config())
        s2 = compute_pre_score(job_mid, _make_config())
        assert s1 > s2

    def test_empty_description_still_scores(self):
        job = _make_job(title="Software Engineer", location="Lahore")
        score = compute_pre_score(job, _make_config())
        assert score > 0

    def test_result_between_0_and_100(self):
        job = _make_job(
            title="Junior React Developer",
            location="Lahore",
            key_skills="React, Next.js, Node.js, TypeScript, Express, MongoDB",
            experience_range="0-1 years",
            description_summary="Junior full-stack frontend engineer trainee intern associate entry-level",
            posted_date="2026-12-03",
        )
        score = compute_pre_score(job, _make_config())
        assert 0 <= score <= 100

    def test_fresh_job_scores_higher(self):
        job_fresh = _make_job(title="Dev", posted_date="2026-12-03")
        job_old = _make_job(title="Dev", posted_date="2026-01-01")
        s1 = compute_pre_score(job_fresh, _make_config())
        s2 = compute_pre_score(job_old, _make_config())
        assert s1 >= s2

    def test_no_posted_date_neutral(self):
        job = _make_job(title="Dev", posted_date="")
        score = compute_pre_score(job, _make_config())
        assert score > 0


# ---------------------------------------------------------------------------
# assign_band
# ---------------------------------------------------------------------------

class TestAssignBand:
    def test_high_band(self):
        assert assign_band(85, {"high": 80, "review": 65, "low": 50}) == FitBand.HIGH.value

    def test_review_band(self):
        assert assign_band(70, {"high": 80, "review": 65, "low": 50}) == FitBand.REVIEW.value

    def test_low_band(self):
        assert assign_band(55, {"high": 80, "review": 65, "low": 50}) == FitBand.LOW.value

    def test_skip_band(self):
        assert assign_band(40, {"high": 80, "review": 65, "low": 50}) == FitBand.SKIP.value

    def test_boundary_80(self):
        assert assign_band(80, {"high": 80, "review": 65, "low": 50}) == FitBand.HIGH.value

    def test_boundary_65(self):
        assert assign_band(65, {"high": 80, "review": 65, "low": 50}) == FitBand.REVIEW.value

    def test_boundary_50(self):
        assert assign_band(50, {"high": 80, "review": 65, "low": 50}) == FitBand.LOW.value

    def test_boundary_49_9(self):
        assert assign_band(49.9, {"high": 80, "review": 65, "low": 50}) == FitBand.SKIP.value

    def test_zero(self):
        assert assign_band(0, {"high": 80, "review": 65, "low": 50}) == FitBand.SKIP.value

    def test_100(self):
        assert assign_band(100, {"high": 80, "review": 65, "low": 50}) == FitBand.HIGH.value

    def test_custom_bands(self):
        assert assign_band(70, {"high": 90, "review": 70, "low": 40}) == FitBand.REVIEW.value


# ---------------------------------------------------------------------------
# compute_weighted_total
# ---------------------------------------------------------------------------

class TestComputeWeightedTotal:
    def test_all_100(self):
        dims = {
            "role_fit": 100, "experience_fit": 100, "technical_fit": 100,
            "location_fit": 100, "seniority_fit": 100, "freshness_evidence": 100,
            "company_quality": 100,
        }
        result = compute_weighted_total(dims, ScoringWeights())
        assert result == 100.0

    def test_all_0(self):
        dims = {
            "role_fit": 0, "experience_fit": 0, "technical_fit": 0,
            "location_fit": 0, "seniority_fit": 0, "freshness_evidence": 0,
            "company_quality": 0,
        }
        result = compute_weighted_total(dims, ScoringWeights())
        assert result == 0.0

    def test_specific_weighted_calc(self):
        dims = {
            "role_fit": 80,
            "experience_fit": 90,
            "technical_fit": 70,
            "location_fit": 100,
            "seniority_fit": 60,
            "freshness_evidence": 50,
            "company_quality": 40,
        }
        w = ScoringWeights()
        expected = (
            80 * 0.20 + 90 * 0.20 + 70 * 0.20
            + 100 * 0.15 + 60 * 0.10 + 50 * 0.10 + 40 * 0.05
        )
        result = compute_weighted_total(dims, w)
        assert result == round(expected, 1)

    def test_missing_dim_treated_as_zero(self):
        dims = {"role_fit": 100}
        result = compute_weighted_total(dims, ScoringWeights())
        assert result == 20.0

    def test_result_is_rounded_float(self):
        dims = {
            "role_fit": 33, "experience_fit": 33, "technical_fit": 33,
            "location_fit": 33, "seniority_fit": 33, "freshness_evidence": 33,
            "company_quality": 33,
        }
        result = compute_weighted_total(dims, ScoringWeights())
        assert isinstance(result, float)
        assert str(result).count(".") == 1
        decimal_part = str(result).split(".")[1]
        assert len(decimal_part) <= 1

    def test_custom_weights(self):
        dims = {"role_fit": 100, "experience_fit": 0, "technical_fit": 0,
                "location_fit": 0, "seniority_fit": 0, "freshness_evidence": 0,
                "company_quality": 0}
        w = ScoringWeights(role_family=50, experience=10, technical=10,
                           location=10, seniority=10, freshness=5, company_quality=5)
        result = compute_weighted_total(dims, w)
        assert result == 50.0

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
    strict: bool = False,
) -> MagicMock:
    # strict=False isolates the experience/region-lock parsers tested here; the strict
    # role/location layer has its own tests in test_eligibility.py.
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
        "strict_eligibility": strict,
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

    def test_two_plus_years_blocked(self):
        """'2+ years' means more than the 2-year maximum (strict 0-2 rule)."""
        job = _make_job(experience_range="2+ years")
        blockers = check_hard_blockers(job, _make_config())
        assert len(blockers) == 1 and "2+ years" in blockers[0]

    def test_strict_mode_adds_role_and_location_blockers(self):
        job = _make_job(title="Account Executive", location="Karachi", experience_range="1 year")
        blockers = check_hard_blockers(job, _make_config(strict=True))
        assert any(b.startswith("role:") for b in blockers)
        assert any(b.startswith("location:") for b in blockers)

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
        assert "5+ years" in blockers[0]


class TestExperienceParsingRegressions:
    """QA H5: decimals, 'X to Y' ranges, and description context."""

    def test_decimal_years_within_limit_not_blocked(self):
        job = _make_job(experience_range="1.5 years")
        assert check_hard_blockers(job, _make_config()) == []

    def test_decimal_years_over_limit_blocked(self):
        job = _make_job(experience_range="2.5 years")
        assert len(check_hard_blockers(job, _make_config())) == 1

    def test_to_range_uses_upper_bound(self):
        job = _make_job(experience_range="2 to 4 years")
        blockers = check_hard_blockers(job, _make_config())
        assert len(blockers) == 1
        assert "4 years" in blockers[0]

    def test_en_dash_range(self):
        job = _make_job(experience_range="1–3 years")
        assert len(check_hard_blockers(job, _make_config())) == 1

    def test_company_age_in_description_not_blocking(self):
        job = _make_job(description_summary=(
            "We are a software house founded 15 years ago with offices in Lahore. "
            "Looking for a React developer."))
        assert check_hard_blockers(job, _make_config()) == []

    def test_description_requirement_with_context_blocks(self):
        job = _make_job(description_summary="Requires 4+ years of professional React work.")
        assert len(check_hard_blockers(job, _make_config())) == 1

    def test_months_requirement(self):
        assert check_hard_blockers(_make_job(experience_range="6 months"), _make_config()) == []
        assert len(check_hard_blockers(_make_job(experience_range="36 months"),
                                       _make_config())) == 1

    def test_version_number_not_years(self):
        job = _make_job(description_summary="Experience with React 18 and Node 20 required.")
        assert check_hard_blockers(job, _make_config()) == []


class TestRegionLockBlocker:
    """QA H8: international remote roles that exclude Pakistan."""

    @pytest.mark.parametrize("text", [
        "Remote (US only)",
        "This role is USA only.",
        "Candidates must be based in the United States.",
        "You must be located in Europe.",
        "Must be legally authorized to work in the UK.",
        "EU residents only",
    ])
    def test_blocked(self, text):
        job = _make_job(location="Remote", description_summary=text)
        blockers = check_hard_blockers(job, _make_config())
        assert any("excludes Pakistan" in b for b in blockers), text

    @pytest.mark.parametrize("text", [
        "Contact us only through the careers portal.",
        "Remote, open to candidates in Pakistan and the Middle East.",
        "We serve clients in the US and Europe from our Lahore office.",
    ])
    def test_not_blocked(self, text):
        job = _make_job(location="Remote", description_summary=text)
        assert check_hard_blockers(job, _make_config()) == []

    def test_flag_disables_check(self):
        cfg = _make_config()
        cfg.settings.filters["remote_requires_pakistan_eligible"] = False
        job = _make_job(location="Remote", description_summary="US only")
        assert check_hard_blockers(job, cfg) == []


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


class TestPreScoreDiscrimination:
    """QA M11: pre-score must separate a real fit from an unrelated job in the same city."""

    def test_fit_vs_unrelated_same_city(self):
        cfg = _make_config()
        fit = _make_job(title="Junior Software Engineer", location="Lahore",
                        description_summary="React, Node.js and MongoDB. Fresh graduates welcome.")
        unrelated = _make_job(title="Accountant", location="Lahore",
                              description_summary="Bookkeeping and tax filing.")
        assert compute_pre_score(fit, cfg) - compute_pre_score(unrelated, cfg) >= 30

    def test_skill_terms_match_whole_words_only(self):
        cfg = _make_config(skills={"tools": ["RAG", "Express"]})
        noisy = _make_job(title="Clerk", description_summary="Average storage, expressive writing.")
        real = _make_job(title="Clerk", description_summary="Build RAG with Express.")
        assert compute_pre_score(real, cfg) > compute_pre_score(noisy, cfg)

    def test_dotted_skill_names_match(self):
        cfg = _make_config(skills={"frontend": ["Next.js", "Node.js"]})
        job = _make_job(title="Clerk", description_summary="Next.js and Node.js required")
        none = _make_job(title="Clerk", description_summary="nothing relevant")
        assert compute_pre_score(job, cfg) > compute_pre_score(none, cfg)

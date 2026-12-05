"""Deterministic scoring: hard-blocker detection, keyword pre-score, band assignment."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from .config import Config, ScoringWeights
from .models import FitBand, Job

_EXP_PATTERN = re.compile(r"(\d+)\+?\s*(?:to\s*\d+\s*)?(?:years?|yrs?|yr)", re.IGNORECASE)

_ENTRY_LEVEL_PATTERN = re.compile(
    r"\b(intern|internship|trainee|fresh\s*grad(?:uate)?|entry[\s-]level|junior|jr\.?|associate)\b",
    re.IGNORECASE,
)

_SENIOR_PATTERN = re.compile(
    r"\b(senior|sr\.?|lead|principal|staff|architect|director|manager|head\sof)\b",
    re.IGNORECASE,
)


def check_hard_blockers(job: Job, config: Config) -> list[str]:
    """Return list of hard-blocker reason strings. Empty means no blockers."""
    blockers: list[str] = []
    max_months = config.settings.filters.get("experience_months_max", 24)

    text = " ".join([job.title, job.experience_range, job.description_summary])
    matches = _EXP_PATTERN.findall(text)
    if matches:
        max_years = max(int(m) for m in matches)
        if max_years * 12 > max_months:
            blockers.append(f"experience >{max_months // 12}yr (found {max_years}yr requirement)")

    return blockers


def compute_pre_score(job: Job, config: Config) -> float:
    """Keyword-based pre-score (0-100). Free, local, deterministic."""
    score = 0.0

    positioning = [p.lower() for p in config.profile.positioning]
    all_skills: list[str] = []
    for group in config.profile.skills.values():
        all_skills.extend(s.lower() for s in group)

    title_lower = job.title.lower()
    desc_lower = job.description_summary.lower()
    combined = f"{title_lower} {desc_lower} {job.key_skills.lower()}"

    # Role match (25 pts)
    role_hits = sum(1 for p in positioning if p.lower() in combined)
    score += min(role_hits / max(len(positioning), 1) * 25, 25)

    # Skill match (35 pts)
    skill_hits = sum(1 for s in all_skills if s in combined)
    score += min(skill_hits / max(len(all_skills), 1) * 35, 35)

    # Location match (20 pts)
    loc_lower = job.location.lower()
    base_city = config.profile.locations.get("base", "").split(",")[0].strip().lower()
    priority_locations = [
        loc.lower() for loc in config.settings.filters.get("location_priority", [])
    ]
    if base_city and base_city in loc_lower:
        score += 20
    elif any(loc in loc_lower for loc in priority_locations[:4]):
        score += 15
    elif "remote" in loc_lower:
        score += 12
    elif loc_lower and loc_lower != "unknown":
        score += 5

    # Experience signal (15 pts)
    exp_text = f"{job.experience_range} {title_lower} {desc_lower}"
    if _ENTRY_LEVEL_PATTERN.search(exp_text):
        score += 15
    elif not _EXP_PATTERN.search(exp_text):
        score += 10
    else:
        matches = _EXP_PATTERN.findall(exp_text)
        max_yr = max(int(m) for m in matches) if matches else 0
        if max_yr <= 2:
            score += 12
        elif max_yr <= 3:
            score += 5

    # Freshness (5 pts)
    if job.posted_date:
        try:
            posted = datetime.fromisoformat(job.posted_date).replace(tzinfo=timezone.utc)
            age_days = (datetime.now(timezone.utc) - posted).days
            if age_days <= 7:
                score += 5
            elif age_days <= 14:
                score += 4
            elif age_days <= 30:
                score += 2
        except (ValueError, TypeError):
            score += 2.5
    else:
        score += 2.5

    return round(min(score, 100.0), 1)


def assign_band(total_score: float, bands: dict[str, int]) -> str:
    """Map a total score to a FitBand string using config thresholds."""
    high = bands.get("high", 80)
    review = bands.get("review", 65)
    low = bands.get("low", 50)

    if total_score >= high:
        return FitBand.HIGH.value
    elif total_score >= review:
        return FitBand.REVIEW.value
    elif total_score >= low:
        return FitBand.LOW.value
    else:
        return FitBand.SKIP.value


def compute_weighted_total(
    dimensions: dict[str, float],
    weights: ScoringWeights,
) -> float:
    """Weighted sum of 7 dimension scores. Result 0-100, rounded to 1 decimal."""
    weight_map = {
        "role_fit": weights.role_family,
        "experience_fit": weights.experience,
        "technical_fit": weights.technical,
        "location_fit": weights.location,
        "seniority_fit": weights.seniority,
        "freshness_evidence": weights.freshness,
        "company_quality": weights.company_quality,
    }
    total = sum(
        dimensions.get(dim, 0.0) * (w / 100.0)
        for dim, w in weight_map.items()
    )
    return round(min(max(total, 0.0), 100.0), 1)

"""Deterministic scoring: hard-blocker detection, keyword pre-score, band assignment."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from .config import Config, ScoringWeights
from .models import FitBand, Job

# Captures "1.5 years", "2+ yrs", "3-5 years", "2 to 4 years", "6 months"; ranges use the upper bound.
# A "+" ("2+ years", "2 years+") means MORE than the number, so "2+" exceeds a 2-year limit.
_EXP_PATTERN = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)\s*(\+)?\s*"
    r"(?:(?:-|–|—|to)\s*(\d+(?:\.\d+)?)\s*(\+)?\s*)?"
    r"(years?|yrs?|months?)\b(\s*\+)?",
    re.IGNORECASE,
)
# "at least 2 years", "minimum of 2 years", "more than 2 years" are open-ended like "2+".
_OPEN_ENDED_BEFORE = re.compile(
    r"(?:at\s+least|minimum(?:\s+of)?|min\.?|more\s+than|over|in\s+excess\s+of)\s*$", re.IGNORECASE,
)
_OPEN_ENDED_EXTRA_MONTHS = 1

# A year count in free-text descriptions only counts as a requirement near one of these words,
# so "founded 15 years ago" does not block a job.
_EXP_CONTEXT = re.compile(r"experien|\bexp\b|professional|industry|relevant|hands[\s-]on", re.IGNORECASE)
_EXP_CONTEXT_WINDOW = 40

_ENTRY_LEVEL_PATTERN = re.compile(
    r"\b(intern|internship|trainee|fresh\s*grad(?:uate)?|entry[\s-]level|junior|jr\.?|associate)\b",
    re.IGNORECASE,
)

_SENIOR_PATTERN = re.compile(
    r"\b(senior|sr\.?|lead|principal|staff|architect|director|manager|head\sof)\b",
    re.IGNORECASE,
)

_REGION_FULL = r"(?i:united\s+states|united\s+kingdom|europe|european\s+union|canada|north\s+america)"
_REGION_ABBR = r"(?:US|U\.S\.|USA|UK|U\.K\.|EU)"
_REGION = rf"(?:(?i:the\s+)?(?:{_REGION_FULL}|{_REGION_ABBR}))"
_REGION_LOCK = re.compile(
    rf"\b{_REGION}[\s-]+(?i:only|residents\s+only)\b"
    rf"|(?i:\bmust\s+(?:be\s+)?(?:located|based|residing|reside|living|live)\s+in\s+){_REGION}\b"
    rf"|(?i:\b(?:legally\s+)?authori[sz]ed\s+to\s+work\s+in\s+){_REGION}\b"
)


_GENERIC_TECH_TITLE = re.compile(r"\b(developer|engineer|programmer|software)\b")
_FULL_SKILL_HITS = 4


def _has_term(term: str, text: str) -> bool:
    """Whole-term match, so 'rag' does not match 'storage' and 'express' not 'expressive'."""
    return re.search(rf"(?<!\w){re.escape(term.lower())}(?!\w)", text) is not None


def _months(value: str, unit: str) -> float:
    n = float(value)
    return n if unit.lower().startswith("mo") else n * 12


def max_experience_months(text: str, require_context: bool = False) -> float | None:
    """Largest experience requirement in months found in text, or None if none stated."""
    found: list[float] = []
    for m in _EXP_PATTERN.finditer(text or ""):
        if require_context:
            window = text[max(0, m.start() - _EXP_CONTEXT_WINDOW): m.end() + _EXP_CONTEXT_WINDOW]
            if not _EXP_CONTEXT.search(window):
                continue
        low, plus_low, high, plus_high, unit, plus_after = m.groups()
        months = _months(high or low, unit)
        open_ended = (plus_after or (plus_high if high else plus_low)
                      or _OPEN_ENDED_BEFORE.search(text[max(0, m.start() - 25): m.start()]))
        found.append(months + _OPEN_ENDED_EXTRA_MONTHS if open_ended else months)
    return max(found) if found else None


def describe_months(months: float) -> str:
    """Human form of a max_experience_months value: 25 -> '2+ years', 36 -> '3 years'."""
    if months % 1 == 0 and months % 12 == _OPEN_ENDED_EXTRA_MONTHS:
        return f"{(months - _OPEN_ENDED_EXTRA_MONTHS) / 12:g}+ years"
    if months % 12 == 0:
        return f"{months / 12:g} years"
    return f"{months:g} months"


def job_experience_months(job: Job) -> float | None:
    """Largest experience requirement (months) in the title, experience field or description."""
    return _job_experience_months(job)


def _job_experience_months(job: Job) -> float | None:
    values = [
        max_experience_months(job.title),
        max_experience_months(job.experience_range),
        max_experience_months(job.description_summary, require_context=True),
    ]
    present = [v for v in values if v is not None]
    return max(present) if present else None


def check_hard_blockers(job: Job, config: Config) -> list[str]:
    """Return list of hard-blocker reason strings. Empty means no blockers."""
    blockers: list[str] = []
    max_months = config.settings.filters.get("experience_months_max", 24)

    months = _job_experience_months(job)
    if months is not None and months > max_months:
        blockers.append(
            f"experience >{max_months / 12:g}yr (found {describe_months(months)} requirement)"
        )

    if config.settings.filters.get("remote_requires_pakistan_eligible", True):
        text = " ".join([job.title, job.location, job.description_summary])
        m = _REGION_LOCK.search(text)
        if m:
            blockers.append(f"location/authorization excludes Pakistan ('{m.group(0).strip()}')")

    # Strict role/location/seniority rules: a high AI score can never override these.
    from .eligibility import evaluate, is_strict
    if is_strict(config):
        covered = {"experience"} if months is not None else set()
        if any(b.startswith("location/") for b in blockers):
            covered.add("location")
        # Age is enforced when storing and listing (30-day window), not as a scoring blocker.
        for kind, reason in evaluate(job, config, check_date=False).rejections:
            if kind not in covered:
                blockers.append(f"{kind}: {reason}")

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

    # Role match (25 pts): one matching target role is a full match; a generic tech title is half.
    if any(_has_term(p, combined) for p in positioning):
        score += 25
    elif _GENERIC_TECH_TITLE.search(title_lower):
        score += 12

    # Skill match (35 pts): a job rarely lists more than a few skills, so 4 distinct hits is full.
    skill_hits = sum(1 for s in set(all_skills) if _has_term(s, combined))
    score += min(skill_hits / _FULL_SKILL_HITS, 1.0) * 35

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
    months = _job_experience_months(job)
    if _ENTRY_LEVEL_PATTERN.search(exp_text):
        score += 15
    elif months is None:
        score += 10
    elif months <= 24:
        score += 12
    elif months <= 36:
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

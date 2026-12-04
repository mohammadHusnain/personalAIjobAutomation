"""Dedup key generation for job listings (PRD §8.4)."""

from __future__ import annotations

from .normalize import normalize_company, normalize_location, normalize_title


def make_dedup_key(company_raw: str, title_raw: str, location_raw: str) -> str:
    """Generate a canonical dedup key from raw job data.

    Formula: lower(normalized_company)|lower(normalized_title)|lower(normalized_location)
    """
    company = normalize_company(company_raw).lower().strip()
    title = normalize_title(title_raw).lower().strip()
    location = normalize_location(location_raw).lower().strip()
    return f"{company}|{title}|{location}"

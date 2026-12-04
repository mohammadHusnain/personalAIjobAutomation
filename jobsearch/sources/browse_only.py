"""Browse-only stubs for LinkedIn and Indeed (PRD §8 — big_board/browse_only).

These adapters NEVER make HTTP requests. They log manual search instructions
and return an empty list. This complies with the PRD security constraint:
"Never bypass CAPTCHAs, logins, rate limits, robots rules or platform terms."
"""

from __future__ import annotations

import logging

from .base import RawListing, SourceAdapter
from .registry import register

logger = logging.getLogger(__name__)


@register
class LinkedInBrowseOnly(SourceAdapter):
    """LinkedIn stub — logs manual search instructions, never scrapes."""

    def __init__(self, **kwargs: object):
        pass

    @property
    def name(self) -> str:
        return "linkedin"

    def available(self) -> bool:
        return True

    async def fetch(self) -> list[RawListing]:
        logger.info(
            "LinkedIn (browse-only): Open https://www.linkedin.com/jobs/ and search manually.\n"
            "  Suggested filters: Experience Level = Entry level, "
            "Location = Pakistan, Sort by = Date posted"
        )
        return []


@register
class IndeedBrowseOnly(SourceAdapter):
    """Indeed stub — logs manual search instructions, never scrapes."""

    def __init__(self, **kwargs: object):
        pass

    @property
    def name(self) -> str:
        return "indeed"

    def available(self) -> bool:
        return True

    async def fetch(self) -> list[RawListing]:
        logger.info(
            "Indeed (browse-only): Open https://pk.indeed.com/ and search manually.\n"
            "  Suggested filters: Experience Level = Entry Level, "
            "Location = Lahore, Date Posted = Last 7 days"
        )
        return []

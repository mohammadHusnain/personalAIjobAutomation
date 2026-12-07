"""Rozee.pk — browse-only (PRD §8 fallback: browser_assisted).

Rozee's search results are rendered by JavaScript; the static HTML contains only empty
placeholder cards (verified 2026-12-05). Reading them would require Rozee's undocumented
internal API, which this tool does not use. The adapter therefore makes no HTTP requests
and logs manual search links instead.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING
from urllib.parse import quote

from .base import RawListing, SourceAdapter
from .registry import register

if TYPE_CHECKING:
    from jobsearch.config import Config

logger = logging.getLogger(__name__)

_SEARCH_URL = "https://www.rozee.pk/job/jsearch/q/{query}"


def manual_search_urls(roles: list[str]) -> list[str]:
    return [_SEARCH_URL.format(query=quote(role, safe="")) for role in roles]


@register
class RozeeBrowseOnly(SourceAdapter):
    """Rozee.pk — logs manual search links, never scrapes."""

    def __init__(self, *, config: Config | None = None, **kwargs: object):
        roles: list[str] = []
        if config is not None:
            filters = getattr(config.settings, "filters", None)
            search_roles = filters.get("search_roles") if isinstance(filters, dict) else None
            roles = ([r for r in search_roles if isinstance(r, str) and r.strip()]
                     if isinstance(search_roles, list) and search_roles
                     else list(config.profile.positioning[:3]))
        self._urls = manual_search_urls(roles or ["Software Engineer"])

    @property
    def name(self) -> str:
        return "rozee"

    def available(self) -> bool:
        return True

    async def fetch(self) -> list[RawListing]:
        logger.info(
            "Rozee.pk (browse-only, results need a browser). Search manually:\n  %s\n"
            "  Then add promising jobs to your shortlist by hand.",
            "\n  ".join(self._urls),
        )
        return []

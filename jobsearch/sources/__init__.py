"""Source adapters package — lazy registration to avoid circular imports."""

from __future__ import annotations

import importlib
import logging

logger = logging.getLogger(__name__)

_ADAPTER_MODULES = [
    "jobsearch.sources.greenhouse",
    "jobsearch.sources.lever",
    "jobsearch.sources.workable",
    "jobsearch.sources.ashby",
    "jobsearch.sources.smartrecruiters",
    "jobsearch.sources.recruitee",
    "jobsearch.sources.remotive",
    "jobsearch.sources.rozee",
    "jobsearch.sources.mustakbil",
    "jobsearch.sources.jobee",
    "jobsearch.sources.browse_only",
]

_registered = False


def _ensure_registered() -> None:
    """Import all adapter modules so their @register decorators fire."""
    global _registered
    if _registered:
        return
    for mod in _ADAPTER_MODULES:
        try:
            importlib.import_module(mod)
        except Exception:
            logger.warning("Failed to import adapter module %s", mod, exc_info=True)
    _registered = True

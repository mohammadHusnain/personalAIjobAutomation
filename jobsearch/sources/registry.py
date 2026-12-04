"""Source adapter registry — discovers and instantiates adapters."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from .base import SourceAdapter

if TYPE_CHECKING:
    from jobsearch.config import SourcesConfig

logger = logging.getLogger(__name__)

_ADAPTERS: dict[str, type[SourceAdapter]] = {}


def register(adapter_cls: type[SourceAdapter]) -> type[SourceAdapter]:
    """Class decorator: register an adapter by its name property."""
    instance = adapter_cls.__new__(adapter_cls)
    adapter_name = type(instance).name.fget(instance)  # type: ignore[union-attr]
    _ADAPTERS[adapter_name] = adapter_cls
    return adapter_cls


def get_enabled_adapters(
    sources_config: SourcesConfig, **kwargs: object
) -> list[SourceAdapter]:
    """Return instantiated adapters for enabled sources, sorted by priority."""
    enabled_names = {s.name for s in sources_config.sources if s.enabled}
    priority_map = {s.name: s.priority for s in sources_config.sources}

    adapters: list[SourceAdapter] = []
    for name, cls in _ADAPTERS.items():
        if name not in enabled_names:
            continue
        try:
            adapter = cls(**kwargs)
            if adapter.available():
                adapters.append(adapter)
            else:
                logger.warning("Adapter %s registered but not available", name)
        except Exception:
            logger.exception("Failed to instantiate adapter %s", name)

    adapters.sort(key=lambda a: priority_map.get(a.name, 99))
    return adapters


def all_registered() -> dict[str, type[SourceAdapter]]:
    """Return all registered adapter classes (for debugging)."""
    return dict(_ADAPTERS)

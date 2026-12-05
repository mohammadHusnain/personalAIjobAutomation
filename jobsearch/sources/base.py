"""Source adapter protocol and raw listing intermediate type (PRD §8)."""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any


@dataclass
class RawListing:
    """Raw data from a source, before normalization."""

    source_name: str
    company_raw: str
    title_raw: str
    location_raw: str
    url: str
    posted_date_raw: str
    description_raw: str
    work_mode_raw: str = ""
    experience_raw: str = ""
    salary_raw: str = ""
    skills_raw: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)


class SourceAdapter(abc.ABC):
    """Contract every source adapter must implement."""

    @property
    @abc.abstractmethod
    def name(self) -> str:
        """Unique identifier matching sources.yaml 'name' field."""
        ...

    @abc.abstractmethod
    def available(self) -> bool:
        """Return True if the source can be fetched now. No network calls."""
        ...

    @abc.abstractmethod
    async def fetch(self) -> list[RawListing]:
        """Fetch listings from the source. Uses shared HttpClient for cache + rate limit."""
        ...

    def _warn(self, message: str) -> None:
        if not hasattr(self, "_warnings"):
            self._warnings: list[str] = []
        self._warnings.append(message)

    def take_warnings(self) -> list[str]:
        """Return and clear partial-failure warnings collected during fetch()."""
        warnings = getattr(self, "_warnings", [])
        self._warnings = []
        return warnings

    def _finish(self, listings: list[RawListing], failures: list[str], attempted: int) -> list[RawListing]:
        """Raise if every request failed; otherwise record partial failures as warnings."""
        if attempted and len(failures) >= attempted:
            raise SourceUnavailableError(self.name, "; ".join(failures[:3]))
        for f in failures:
            self._warn(f)
        return listings


class SourceUnavailableError(Exception):
    """Raised when a source cannot be reached or returns unexpected data."""

    def __init__(self, source_name: str, reason: str):
        self.source_name = source_name
        self.reason = reason
        super().__init__(f"Source '{source_name}' unavailable: {reason}")


def describe_error(exc: BaseException) -> str:
    """Short, secret-free description of a fetch failure for user-facing reports."""
    text = str(exc).splitlines()[0] if str(exc) else ""
    return f"{exc.__class__.__name__}: {text}"[:200]

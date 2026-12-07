"""Load & validate profile, sources, and settings from YAML config files."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ConfigError(f"Config file not found: {path}")
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ConfigError(f"Config file must be a YAML mapping: {path}")
    return data


class ConfigError(Exception):
    pass


@dataclass
class ProfileConfig:
    name: str
    experience_years: float
    current_role: str
    positioning: list[str]
    skills: dict[str, list[str]]
    notable_projects: list[dict[str, Any]]
    locations: dict[str, Any]
    links: dict[str, str]
    cv_path: str

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> ProfileConfig:
        required = ["experience_years", "positioning", "skills", "locations"]
        for key in required:
            if key not in d:
                raise ConfigError(f"profile.yaml missing required key: {key}")
        return cls(
            name=d.get("name", ""),
            experience_years=float(d["experience_years"]),
            current_role=d.get("current_role", ""),
            positioning=d["positioning"],
            skills=d["skills"],
            notable_projects=d.get("notable_projects", []),
            locations=d["locations"],
            links=d.get("links", {}),
            cv_path=d.get("cv_path", ""),
        )


@dataclass
class SourceEntry:
    name: str
    display_name: str
    source_type: str
    access_method: str
    docs_url: str
    free_quota: str
    terms_attribution: str
    enabled: bool
    priority: int
    fallback: str | None

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> SourceEntry:
        return cls(
            name=d["name"],
            display_name=d.get("display_name", d["name"]),
            source_type=d.get("source_type", ""),
            access_method=d.get("access_method", ""),
            docs_url=d.get("docs_url", ""),
            free_quota=d.get("free_quota", ""),
            terms_attribution=d.get("terms_attribution", ""),
            enabled=d.get("enabled", True),
            priority=d.get("priority", 5),
            fallback=d.get("fallback"),
        )


@dataclass
class SourcesConfig:
    sources: list[SourceEntry]
    company_career_pages: list[dict[str, str]]

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> SourcesConfig:
        raw_sources = d.get("sources", [])
        if not isinstance(raw_sources, list):
            raise ConfigError("sources.yaml: 'sources' must be a list")
        sources = [SourceEntry.from_dict(s) for s in raw_sources]
        return cls(
            sources=sources,
            company_career_pages=d.get("company_career_pages", []),
        )


@dataclass
class ScoringWeights:
    role_family: int = 20
    experience: int = 20
    technical: int = 20
    location: int = 15
    seniority: int = 10
    freshness: int = 10
    company_quality: int = 5

    def total(self) -> int:
        return (
            self.role_family + self.experience + self.technical
            + self.location + self.seniority + self.freshness
            + self.company_quality
        )

    def validate(self) -> None:
        if self.total() != 100:
            raise ConfigError(
                f"Scoring weights must sum to 100, got {self.total()}"
            )


@dataclass
class SettingsConfig:
    weights: ScoringWeights
    bands: dict[str, int]
    filters: dict[str, Any]
    cache: dict[str, Any]
    rate_limit: dict[str, Any]
    storage: dict[str, Any]
    reporting: dict[str, Any]
    refresh: dict[str, Any] = field(default_factory=dict)

    @property
    def timezone(self) -> str:
        """IANA timezone for the refresh schedule and date-only postings."""
        tz = self.refresh.get("timezone") if isinstance(self.refresh, dict) else None
        return tz if isinstance(tz, str) and tz else "Asia/Karachi"

    @property
    def max_age_days(self) -> int:
        days = self.refresh.get("max_age_days", 30) if isinstance(self.refresh, dict) else 30
        return min(int(days), 30)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> SettingsConfig:
        scoring = d.get("scoring", {})
        w = scoring.get("weights", {})
        weights = ScoringWeights(**{k: int(v) for k, v in w.items()})
        weights.validate()
        return cls(
            weights=weights,
            bands=scoring.get("bands", {"high": 80, "review": 65, "low": 50}),
            filters=d.get("filters", {}),
            cache=d.get("cache", {}),
            rate_limit=d.get("rate_limit", {}),
            storage=d.get("storage", {}),
            reporting=d.get("reporting", {}),
            refresh=d.get("refresh", {}) or {},
        )


@dataclass
class Config:
    profile: ProfileConfig
    sources: SourcesConfig
    settings: SettingsConfig
    root: Path = field(default_factory=_project_root)

    @property
    def db_path(self) -> Path:
        return self.root / self.settings.storage.get("db_path", "data/jobsearch.db")

    @property
    def exports_dir(self) -> Path:
        return self.root / self.settings.storage.get("exports_dir", "data/exports")

    @property
    def reports_dir(self) -> Path:
        return self.root / self.settings.storage.get("reports_dir", "data/reports")

    @property
    def packs_dir(self) -> Path:
        return self.root / self.settings.storage.get("packs_dir", "data/packs")

    @property
    def logs_dir(self) -> Path:
        return self.root / self.settings.storage.get("logs_dir", "data/logs")

    @property
    def cache_dir(self) -> Path:
        return self.root / self.settings.cache.get("directory", "data/cache")


def load_config(root: Path | None = None) -> Config:
    """Load all config files and .env, validate, and return a Config object."""
    root = root or _project_root()
    config_dir = root / "config"

    env_path = root / ".env"
    if env_path.exists():
        load_dotenv(env_path)

    profile = ProfileConfig.from_dict(_load_yaml(config_dir / "profile.yaml"))
    sources = SourcesConfig.from_dict(_load_yaml(config_dir / "sources.yaml"))
    settings = SettingsConfig.from_dict(_load_yaml(config_dir / "settings.yaml"))

    exp_max = settings.filters.get("experience_months_max", 24)
    if exp_max > 24:
        raise ConfigError(
            f"experience_months_max cannot exceed 24 (got {exp_max})"
        )
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(settings.timezone)
    except Exception as exc:
        raise ConfigError(f"refresh.timezone '{settings.timezone}' is not a valid timezone") from exc

    return Config(profile=profile, sources=sources, settings=settings, root=root)

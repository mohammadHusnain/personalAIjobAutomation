"""Tests for configuration loading and validation."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from jobsearch.config import (
    Config,
    ConfigError,
    ProfileConfig,
    ScoringWeights,
    SettingsConfig,
    SourceEntry,
    SourcesConfig,
    load_config,
)


# ---------------------------------------------------------------------------
# ProfileConfig
# ---------------------------------------------------------------------------

class TestProfileConfig:
    def _minimal(self, **overrides) -> dict:
        base = {
            "experience_years": 1.5,
            "positioning": ["Junior Software Developer"],
            "skills": {"languages": ["Python"]},
            "locations": {"base": "Lahore"},
        }
        base.update(overrides)
        return base

    def test_from_dict_minimal(self):
        p = ProfileConfig.from_dict(self._minimal())
        assert p.experience_years == 1.5
        assert p.positioning == ["Junior Software Developer"]
        assert p.name == ""
        assert p.cv_path == ""

    def test_from_dict_full(self):
        p = ProfileConfig.from_dict(self._minimal(
            name="Test User",
            current_role="Intern",
            cv_path="cv.pdf",
            links={"github": "https://github.com/test"},
        ))
        assert p.name == "Test User"
        assert p.current_role == "Intern"
        assert p.links["github"] == "https://github.com/test"

    def test_missing_experience_years(self):
        d = self._minimal()
        del d["experience_years"]
        with pytest.raises(ConfigError, match="experience_years"):
            ProfileConfig.from_dict(d)

    def test_missing_positioning(self):
        d = self._minimal()
        del d["positioning"]
        with pytest.raises(ConfigError, match="positioning"):
            ProfileConfig.from_dict(d)

    def test_missing_skills(self):
        d = self._minimal()
        del d["skills"]
        with pytest.raises(ConfigError, match="skills"):
            ProfileConfig.from_dict(d)

    def test_missing_locations(self):
        d = self._minimal()
        del d["locations"]
        with pytest.raises(ConfigError, match="locations"):
            ProfileConfig.from_dict(d)

    def test_experience_years_coerced_to_float(self):
        p = ProfileConfig.from_dict(self._minimal(experience_years=2))
        assert isinstance(p.experience_years, float)
        assert p.experience_years == 2.0


# ---------------------------------------------------------------------------
# SourceEntry
# ---------------------------------------------------------------------------

class TestSourceEntry:
    def test_from_dict_minimal(self):
        s = SourceEntry.from_dict({"name": "greenhouse"})
        assert s.name == "greenhouse"
        assert s.display_name == "greenhouse"
        assert s.enabled is True
        assert s.priority == 5
        assert s.fallback is None

    def test_from_dict_full(self):
        s = SourceEntry.from_dict({
            "name": "rozee",
            "display_name": "Rozee.pk",
            "source_type": "job_board",
            "access_method": "html_scraping",
            "docs_url": "https://rozee.pk",
            "free_quota": "public",
            "terms_attribution": "Required",
            "enabled": False,
            "priority": 3,
            "fallback": "linkedin",
        })
        assert s.display_name == "Rozee.pk"
        assert s.enabled is False
        assert s.priority == 3
        assert s.fallback == "linkedin"

    def test_missing_name_raises(self):
        with pytest.raises(KeyError):
            SourceEntry.from_dict({})


# ---------------------------------------------------------------------------
# SourcesConfig
# ---------------------------------------------------------------------------

class TestSourcesConfig:
    def test_from_dict_empty(self):
        sc = SourcesConfig.from_dict({"sources": []})
        assert sc.sources == []
        assert sc.company_career_pages == []

    def test_from_dict_with_sources(self):
        sc = SourcesConfig.from_dict({
            "sources": [{"name": "greenhouse"}, {"name": "lever"}],
            "company_career_pages": [{"name": "Acme", "careers_url": "https://acme.com"}],
        })
        assert len(sc.sources) == 2
        assert sc.sources[0].name == "greenhouse"
        assert len(sc.company_career_pages) == 1

    def test_sources_not_list_raises(self):
        with pytest.raises(ConfigError, match="must be a list"):
            SourcesConfig.from_dict({"sources": "not_a_list"})

    def test_missing_sources_key_defaults(self):
        sc = SourcesConfig.from_dict({})
        assert sc.sources == []


# ---------------------------------------------------------------------------
# ScoringWeights
# ---------------------------------------------------------------------------

class TestScoringWeights:
    def test_default_total_is_100(self):
        w = ScoringWeights()
        assert w.total() == 100
        w.validate()

    def test_custom_valid_weights(self):
        w = ScoringWeights(
            role_family=25, experience=25, technical=20,
            location=10, seniority=10, freshness=5, company_quality=5,
        )
        assert w.total() == 100
        w.validate()

    def test_invalid_weights_raise(self):
        w = ScoringWeights(role_family=50)  # total != 100
        with pytest.raises(ConfigError, match="must sum to 100"):
            w.validate()


# ---------------------------------------------------------------------------
# SettingsConfig
# ---------------------------------------------------------------------------

class TestSettingsConfig:
    def test_from_dict_defaults(self):
        s = SettingsConfig.from_dict({})
        assert s.weights.total() == 100
        assert s.bands == {"high": 80, "review": 65, "low": 50}

    def test_from_dict_custom_weights(self):
        s = SettingsConfig.from_dict({
            "scoring": {
                "weights": {
                    "role_family": 25, "experience": 25, "technical": 20,
                    "location": 10, "seniority": 10, "freshness": 5,
                    "company_quality": 5,
                },
            },
        })
        assert s.weights.role_family == 25
        assert s.weights.total() == 100

    def test_bad_weights_raise(self):
        with pytest.raises(ConfigError, match="must sum to 100"):
            SettingsConfig.from_dict({
                "scoring": {"weights": {"role_family": 99}},
            })


# ---------------------------------------------------------------------------
# Config properties
# ---------------------------------------------------------------------------

class TestConfigProperties:
    def test_db_path_default(self):
        cfg = Config(
            profile=ProfileConfig.from_dict({
                "experience_years": 1, "positioning": ["Dev"],
                "skills": {"a": ["b"]}, "locations": {"base": "X"},
            }),
            sources=SourcesConfig.from_dict({}),
            settings=SettingsConfig.from_dict({}),
            root=Path("/fake"),
        )
        assert cfg.db_path == Path("/fake/data/jobsearch.db")
        assert cfg.exports_dir == Path("/fake/data/exports")
        assert cfg.reports_dir == Path("/fake/data/reports")
        assert cfg.logs_dir == Path("/fake/data/logs")
        assert cfg.cache_dir == Path("/fake/data/cache")


# ---------------------------------------------------------------------------
# load_config integration
# ---------------------------------------------------------------------------

class TestLoadConfig:
    def test_loads_from_project(self, tmp_project: Path):
        cfg = load_config(tmp_project)
        assert cfg.root == tmp_project
        assert len(cfg.sources.sources) > 0
        assert cfg.profile.experience_years > 0

    def test_missing_config_dir_raises(self, tmp_path: Path):
        with pytest.raises(ConfigError, match="not found"):
            load_config(tmp_path)

    def test_missing_profile_yaml_raises(self, tmp_project: Path):
        (tmp_project / "config" / "profile.yaml").unlink()
        with pytest.raises(ConfigError, match="profile.yaml"):
            load_config(tmp_project)

    def test_missing_sources_yaml_raises(self, tmp_project: Path):
        (tmp_project / "config" / "sources.yaml").unlink()
        with pytest.raises(ConfigError, match="sources.yaml"):
            load_config(tmp_project)

    def test_missing_settings_yaml_raises(self, tmp_project: Path):
        (tmp_project / "config" / "settings.yaml").unlink()
        with pytest.raises(ConfigError, match="settings.yaml"):
            load_config(tmp_project)

    def test_malformed_yaml_raises(self, tmp_project: Path):
        (tmp_project / "config" / "profile.yaml").write_text(
            "not_a_mapping", encoding="utf-8"
        )
        with pytest.raises(ConfigError, match="YAML mapping"):
            load_config(tmp_project)

    def test_experience_months_max_over_24_raises(self, tmp_project: Path):
        settings_path = tmp_project / "config" / "settings.yaml"
        data = yaml.safe_load(settings_path.read_text(encoding="utf-8"))
        data.setdefault("filters", {})["experience_months_max"] = 36
        settings_path.write_text(yaml.dump(data), encoding="utf-8")
        with pytest.raises(ConfigError, match="experience_months_max"):
            load_config(tmp_project)

    def test_loads_dotenv(self, tmp_project: Path):
        (tmp_project / ".env").write_text("TEST_VAR_XYZ=hello\n", encoding="utf-8")
        load_config(tmp_project)
        import os
        assert os.environ.get("TEST_VAR_XYZ") == "hello"

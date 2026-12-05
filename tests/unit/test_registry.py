"""Tests for the source adapter registry."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from jobsearch.sources.base import SourceAdapter
from jobsearch.sources.registry import _ADAPTERS, all_registered, get_enabled_adapters, register


class _DummyAdapter(SourceAdapter):
    @property
    def name(self) -> str:
        return "dummy"

    def available(self) -> bool:
        return True

    async def fetch(self):
        return []


class _UnavailableAdapter(SourceAdapter):
    @property
    def name(self) -> str:
        return "unavailable"

    def available(self) -> bool:
        return False

    async def fetch(self):
        return []


class _BrokenAdapter(SourceAdapter):
    @property
    def name(self) -> str:
        return "broken"

    def available(self) -> bool:
        raise RuntimeError("init boom")

    async def fetch(self):
        return []


@pytest.fixture(autouse=True)
def _clean_registry():
    """Save and restore the registry around each test."""
    saved = dict(_ADAPTERS)
    yield
    _ADAPTERS.clear()
    _ADAPTERS.update(saved)


def _make_sources_config(entries: list[dict]) -> MagicMock:
    cfg = MagicMock()
    sources = []
    for e in entries:
        s = MagicMock()
        s.name = e["name"]
        s.enabled = e.get("enabled", True)
        s.priority = e.get("priority", 5)
        sources.append(s)
    cfg.sources = sources
    return cfg


class TestRegisterDecorator:
    def test_registers_adapter_by_name(self):
        @register
        class MyAdapter(_DummyAdapter):
            @property
            def name(self) -> str:
                return "my_test_adapter"

        assert "my_test_adapter" in _ADAPTERS
        assert _ADAPTERS["my_test_adapter"] is MyAdapter

    def test_returns_same_class(self):
        @register
        class AnotherAdapter(_DummyAdapter):
            @property
            def name(self) -> str:
                return "another_test"

        assert AnotherAdapter is _ADAPTERS["another_test"]


class TestAllRegistered:
    def test_returns_dict(self):
        result = all_registered()
        assert isinstance(result, dict)

    def test_contains_registered_adapters(self):
        @register
        class RegTest(_DummyAdapter):
            @property
            def name(self) -> str:
                return "reg_test_all"

        assert "reg_test_all" in all_registered()


class TestGetEnabledAdapters:
    def test_returns_enabled_available_adapters(self):
        @register
        class EnabledAdapter(_DummyAdapter):
            def __init__(self, **kwargs):
                pass

            @property
            def name(self) -> str:
                return "enabled_one"

        cfg = _make_sources_config([{"name": "enabled_one"}])
        adapters = get_enabled_adapters(cfg)
        assert len(adapters) == 1
        assert adapters[0].name == "enabled_one"

    def test_skips_disabled_adapters(self):
        @register
        class DisabledAdapter(_DummyAdapter):
            def __init__(self, **kwargs):
                pass

            @property
            def name(self) -> str:
                return "disabled_one"

        cfg = _make_sources_config([{"name": "disabled_one", "enabled": False}])
        adapters = get_enabled_adapters(cfg)
        assert len(adapters) == 0

    def test_skips_unavailable_adapters(self):
        @register
        class UnavailReg(_UnavailableAdapter):
            def __init__(self, **kwargs):
                pass

            @property
            def name(self) -> str:
                return "unavail_reg"

        cfg = _make_sources_config([{"name": "unavail_reg"}])
        adapters = get_enabled_adapters(cfg)
        assert len(adapters) == 0

    def test_handles_broken_adapter(self):
        @register
        class BrokenReg(_BrokenAdapter):
            def __init__(self, **kwargs):
                pass

            @property
            def name(self) -> str:
                return "broken_reg"

        cfg = _make_sources_config([{"name": "broken_reg"}])
        adapters = get_enabled_adapters(cfg)
        assert len(adapters) == 0

    def test_sorted_by_priority(self):
        @register
        class LowPri(_DummyAdapter):
            def __init__(self, **kwargs):
                pass

            @property
            def name(self) -> str:
                return "low_pri"

        @register
        class HighPri(_DummyAdapter):
            def __init__(self, **kwargs):
                pass

            @property
            def name(self) -> str:
                return "high_pri"

        cfg = _make_sources_config([
            {"name": "low_pri", "priority": 10},
            {"name": "high_pri", "priority": 1},
        ])
        adapters = get_enabled_adapters(cfg)
        assert len(adapters) == 2
        assert adapters[0].name == "high_pri"
        assert adapters[1].name == "low_pri"

    def test_passes_kwargs_to_constructor(self):
        received = {}

        @register
        class KwargAdapter(_DummyAdapter):
            def __init__(self, **kwargs):
                received.update(kwargs)

            @property
            def name(self) -> str:
                return "kwarg_test"

        cfg = _make_sources_config([{"name": "kwarg_test"}])
        get_enabled_adapters(cfg, http_client="fake_http", config="fake_cfg")
        assert received["http_client"] == "fake_http"
        assert received["config"] == "fake_cfg"

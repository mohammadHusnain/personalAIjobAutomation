"""Tests for the HTTP response cache."""

from __future__ import annotations

import json
import time
from pathlib import Path
from unittest.mock import patch

from jobsearch.sources.http_client import ResponseCache


class TestResponseCache:
    def test_miss_returns_none(self, tmp_path: Path):
        cache = ResponseCache(tmp_path, {"listings": 12})
        assert cache.get("https://example.com/jobs") is None

    def test_hit_returns_body(self, tmp_path: Path):
        cache = ResponseCache(tmp_path, {"listings": 12})
        cache.put("https://example.com/jobs", '{"jobs": []}')
        assert cache.get("https://example.com/jobs") == '{"jobs": []}'

    def test_expired_returns_none(self, tmp_path: Path):
        cache = ResponseCache(tmp_path, {"listings": 1})  # 1 hour TTL
        cache.put("https://example.com/jobs", "body")
        # Manually expire the entry
        for f in tmp_path.glob("*.json"):
            data = json.loads(f.read_text(encoding="utf-8"))
            data["cached_at"] = time.time() - 7200  # 2 hours ago
            f.write_text(json.dumps(data), encoding="utf-8")
        assert cache.get("https://example.com/jobs") is None

    def test_category_ttl(self, tmp_path: Path):
        cache = ResponseCache(tmp_path, {"listings": 1, "company_pages": 48})
        cache.put("https://example.com/page", "body", category="company_pages")
        # Expire by 2 hours — should still be valid for company_pages (48h TTL)
        for f in tmp_path.glob("*.json"):
            data = json.loads(f.read_text(encoding="utf-8"))
            data["cached_at"] = time.time() - 7200  # 2 hours ago
            f.write_text(json.dumps(data), encoding="utf-8")
        assert cache.get("https://example.com/page", category="company_pages") == "body"

    def test_clear_expired_removes_stale(self, tmp_path: Path):
        cache = ResponseCache(tmp_path, {"listings": 1})
        cache.put("https://a.com", "body-a")
        cache.put("https://b.com", "body-b")
        # Expire all entries
        for f in tmp_path.glob("*.json"):
            data = json.loads(f.read_text(encoding="utf-8"))
            data["cached_at"] = time.time() - 7200
            f.write_text(json.dumps(data), encoding="utf-8")
        removed = cache.clear_expired()
        assert removed == 2
        assert list(tmp_path.glob("*.json")) == []

    def test_clear_expired_keeps_fresh(self, tmp_path: Path):
        cache = ResponseCache(tmp_path, {"listings": 12})
        cache.put("https://fresh.com", "fresh-body")
        removed = cache.clear_expired()
        assert removed == 0
        assert cache.get("https://fresh.com") == "fresh-body"

    def test_corrupted_file_returns_none(self, tmp_path: Path):
        cache = ResponseCache(tmp_path, {"listings": 12})
        cache.put("https://example.com", "body")
        # Corrupt the cache file
        for f in tmp_path.glob("*.json"):
            f.write_text("not json", encoding="utf-8")
        assert cache.get("https://example.com") is None

    def test_creates_cache_dir(self, tmp_path: Path):
        cache_dir = tmp_path / "sub" / "cache"
        cache = ResponseCache(cache_dir, {"listings": 12})
        assert cache_dir.exists()

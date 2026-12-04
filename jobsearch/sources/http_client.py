"""Cached, rate-limited HTTP client for source adapters (PRD §12.3, §5.1)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections import defaultdict
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

USER_AGENT = "jobsearch-cli/0.1 (personal job search tool)"


# ---------------------------------------------------------------------------
# Response cache — file-based JSON with per-category TTL
# ---------------------------------------------------------------------------

class ResponseCache:
    """File-based HTTP response cache."""

    def __init__(self, cache_dir: Path, ttl_config: dict[str, int]):
        """
        Args:
            cache_dir: Directory for cache files.
            ttl_config: Maps category name to TTL in hours, e.g. {"listings": 12}.
        """
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.ttl_seconds = {k: v * 3600 for k, v in ttl_config.items()}

    def _key(self, url: str) -> str:
        return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]

    def _path(self, key: str) -> Path:
        return self.cache_dir / f"{key}.json"

    def get(self, url: str, category: str = "listings") -> str | None:
        """Return cached body if fresh; None if expired or missing."""
        path = self._path(self._key(url))
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
        ttl = self.ttl_seconds.get(category, self.ttl_seconds.get("listings", 43200))
        if time.time() - data.get("cached_at", 0) > ttl:
            return None
        return data.get("body")

    def put(self, url: str, body: str, category: str = "listings") -> None:
        """Store response body with timestamp."""
        path = self._path(self._key(url))
        data = {
            "url": url,
            "category": category,
            "cached_at": time.time(),
            "body": body,
        }
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def clear_expired(self) -> int:
        """Remove all expired entries. Returns count removed."""
        removed = 0
        for path in self.cache_dir.glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                cat = data.get("category", "listings")
                ttl = self.ttl_seconds.get(cat, 43200)
                if time.time() - data.get("cached_at", 0) > ttl:
                    path.unlink()
                    removed += 1
            except (json.JSONDecodeError, OSError, KeyError):
                path.unlink(missing_ok=True)
                removed += 1
        return removed


# ---------------------------------------------------------------------------
# Rate limiter — per-source sleep-based throttle with global cap
# ---------------------------------------------------------------------------

class RateLimiter:
    """Per-source rate limiter with global request cap."""

    def __init__(self, min_interval: float = 2.0, max_requests: int = 60):
        self.min_interval = min_interval
        self.max_requests = max_requests
        self._last_request: dict[str, float] = defaultdict(float)
        self._total_requests = 0

    async def acquire(self, source_name: str) -> None:
        """Wait until the next request to this source is allowed."""
        if self._total_requests >= self.max_requests:
            raise RuntimeError(
                f"Rate limit: max {self.max_requests} requests per run exceeded"
            )
        elapsed = time.monotonic() - self._last_request[source_name]
        if elapsed < self.min_interval:
            await asyncio.sleep(self.min_interval - elapsed)
        self._last_request[source_name] = time.monotonic()
        self._total_requests += 1

    @property
    def requests_remaining(self) -> int:
        return max(0, self.max_requests - self._total_requests)

    def reset(self) -> None:
        self._last_request.clear()
        self._total_requests = 0


# ---------------------------------------------------------------------------
# HTTP client — wraps httpx with cache + rate limit
# ---------------------------------------------------------------------------

class HttpClient:
    """HTTP client that enforces caching and rate limiting."""

    def __init__(self, cache: ResponseCache, rate_limiter: RateLimiter):
        self.cache = cache
        self.rate_limiter = rate_limiter

    async def get(
        self,
        url: str,
        source_name: str,
        cache_category: str = "listings",
        headers: dict[str, str] | None = None,
        timeout: float = 30.0,
    ) -> str:
        """GET a URL: check cache first, respect rate limits. Returns body text."""
        cached = self.cache.get(url, category=cache_category)
        if cached is not None:
            return cached

        await self.rate_limiter.acquire(source_name)

        all_headers = {"User-Agent": USER_AGENT}
        if headers:
            all_headers.update(headers)

        async with httpx.AsyncClient(verify=True) as client:
            response = await client.get(url, headers=all_headers, timeout=timeout)
            response.raise_for_status()
            body = response.text

        self.cache.put(url, body, category=cache_category)
        logger.info("Fetched %s (%d bytes)", url, len(body))
        return body

"""Cached, rate-limited HTTP client for source adapters (PRD §12.3, §5.1)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

logger = logging.getLogger(__name__)

USER_AGENT = "jobsearch-cli/0.1 (personal job search tool)"


# ---------------------------------------------------------------------------
# Response cache — file-based JSON with per-category TTL
# ---------------------------------------------------------------------------

_MIN_TTL_HOURS = {"remotive": 6}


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
        # Source terms that must hold whatever the settings say (Remotive: max ~4 fetches/day).
        for category, hours in _MIN_TTL_HOURS.items():
            self.ttl_seconds[category] = max(self.ttl_seconds.get(category, 0), hours * 3600)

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
# HTTP client — wraps httpx with cache + rate limit + robots.txt + one retry
# ---------------------------------------------------------------------------

class RobotsDisallowedError(PermissionError):
    """robots.txt forbids fetching this URL, or robots.txt could not be read safely."""


_RETRY_STATUSES = {429, 500, 502, 503, 504}
_MAX_RETRY_AFTER = 30.0


class HttpClient:
    """HTTP client that enforces caching, rate limiting and robots.txt rules."""

    def __init__(
        self,
        cache: ResponseCache,
        rate_limiter: RateLimiter,
        *,
        respect_robots: bool = True,
        max_retries: int = 1,
        backoff_seconds: float = 2.0,
    ):
        self.cache = cache
        self.rate_limiter = rate_limiter
        self.respect_robots = respect_robots
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self._robots: dict[str, RobotFileParser] = {}

    async def _robots_parser(
        self, client: httpx.AsyncClient, url: str, source_name: str, headers: dict[str, str],
    ) -> RobotFileParser:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin in self._robots:
            return self._robots[origin]

        robots_url = f"{origin}/robots.txt"
        body = self.cache.get(robots_url, category="company_pages")
        if body is None:
            await self.rate_limiter.acquire(source_name)
            try:
                resp = await client.get(robots_url, headers=headers, timeout=15.0)
            except httpx.HTTPError as exc:
                raise RobotsDisallowedError(
                    f"robots.txt unreachable for {origin} ({exc.__class__.__name__}); skipping"
                ) from exc
            if resp.status_code >= 500:
                raise RobotsDisallowedError(
                    f"robots.txt returned {resp.status_code} for {origin}; skipping"
                )
            # RFC 9309: a 4xx robots.txt means no restrictions.
            body = "" if resp.status_code >= 400 else resp.text
            self.cache.put(robots_url, body, category="company_pages")

        parser = RobotFileParser()
        parser.parse(body.splitlines())
        self._robots[origin] = parser
        return parser

    def _retry_delay(self, response: httpx.Response | None, attempt: int) -> float:
        if response is not None:
            retry_after = response.headers.get("Retry-After", "")
            if retry_after.isdigit():
                return min(float(retry_after), _MAX_RETRY_AFTER)
        return self.backoff_seconds * (attempt + 1)

    async def get(
        self,
        url: str,
        source_name: str,
        cache_category: str = "listings",
        headers: dict[str, str] | None = None,
        timeout: float = 30.0,
    ) -> str:
        """GET a URL: cache first, then robots.txt, rate limit, one retry. Returns body text."""
        cached = self.cache.get(url, category=cache_category)
        if cached is not None:
            return cached

        all_headers = {"User-Agent": USER_AGENT}
        if headers:
            all_headers.update(headers)

        async with httpx.AsyncClient(verify=True, follow_redirects=True) as client:
            if self.respect_robots:
                parser = await self._robots_parser(client, url, source_name, all_headers)
                if not parser.can_fetch(USER_AGENT, url):
                    raise RobotsDisallowedError(f"robots.txt disallows {url}")

            response: httpx.Response | None = None
            for attempt in range(self.max_retries + 1):
                await self.rate_limiter.acquire(source_name)
                try:
                    response = await client.get(url, headers=all_headers, timeout=timeout)
                except httpx.TransportError:
                    if attempt < self.max_retries:
                        await asyncio.sleep(self._retry_delay(None, attempt))
                        continue
                    raise
                if response.status_code in _RETRY_STATUSES and attempt < self.max_retries:
                    await asyncio.sleep(self._retry_delay(response, attempt))
                    continue
                break

            assert response is not None
            response.raise_for_status()
            body = response.text

        self.cache.put(url, body, category=cache_category)
        logger.info("Fetched %s (%d bytes)", url, len(body))
        return body

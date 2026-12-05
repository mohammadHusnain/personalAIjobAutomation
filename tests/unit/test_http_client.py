"""Tests for HttpClient: cache integration, rate limiting, user-agent."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from jobsearch.sources.http_client import HttpClient, RateLimiter, ResponseCache, USER_AGENT


class TestHttpClient:
    def _make_client(self, cache: ResponseCache | None = None, rate_limiter: RateLimiter | None = None):
        cache = cache or MagicMock(spec=ResponseCache)
        rl = rate_limiter or MagicMock(spec=RateLimiter)
        if isinstance(rl, MagicMock):
            rl.acquire = AsyncMock()
        return HttpClient(cache, rl, respect_robots=False)

    def test_returns_cached_response(self):
        cache = MagicMock(spec=ResponseCache)
        cache.get.return_value = '{"cached": true}'
        rl = MagicMock(spec=RateLimiter)
        rl.acquire = AsyncMock()
        client = HttpClient(cache, rl, respect_robots=False)

        result = asyncio.run(client.get("https://example.com", "test"))
        assert result == '{"cached": true}'
        cache.get.assert_called_once()
        rl.acquire.assert_not_called()

    @patch("jobsearch.sources.http_client.httpx.AsyncClient")
    def test_fetches_on_cache_miss(self, mock_client_cls):
        cache = MagicMock(spec=ResponseCache)
        cache.get.return_value = None
        rl = MagicMock(spec=RateLimiter)
        rl.acquire = AsyncMock()

        mock_response = MagicMock()
        mock_response.text = '{"fresh": true}'
        mock_response.raise_for_status = MagicMock()

        mock_instance = MagicMock()
        mock_instance.get = AsyncMock(return_value=mock_response)
        mock_instance.__aenter__ = AsyncMock(return_value=mock_instance)
        mock_instance.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_instance

        client = HttpClient(cache, rl, respect_robots=False)
        result = asyncio.run(client.get("https://example.com/api", "source1"))

        assert result == '{"fresh": true}'
        rl.acquire.assert_called_once_with("source1")
        cache.put.assert_called_once()

    @patch("jobsearch.sources.http_client.httpx.AsyncClient")
    def test_uses_correct_user_agent(self, mock_client_cls):
        cache = MagicMock(spec=ResponseCache)
        cache.get.return_value = None
        rl = MagicMock(spec=RateLimiter)
        rl.acquire = AsyncMock()

        mock_response = MagicMock()
        mock_response.text = "ok"
        mock_response.raise_for_status = MagicMock()

        mock_instance = MagicMock()
        mock_instance.get = AsyncMock(return_value=mock_response)
        mock_instance.__aenter__ = AsyncMock(return_value=mock_instance)
        mock_instance.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_instance

        client = HttpClient(cache, rl, respect_robots=False)
        asyncio.run(client.get("https://example.com", "s"))

        call_kwargs = mock_instance.get.call_args
        headers = call_kwargs.kwargs.get("headers", call_kwargs[1].get("headers", {}))
        assert headers["User-Agent"] == USER_AGENT

    @patch("jobsearch.sources.http_client.httpx.AsyncClient")
    def test_custom_headers_merged(self, mock_client_cls):
        cache = MagicMock(spec=ResponseCache)
        cache.get.return_value = None
        rl = MagicMock(spec=RateLimiter)
        rl.acquire = AsyncMock()

        mock_response = MagicMock()
        mock_response.text = "ok"
        mock_response.raise_for_status = MagicMock()

        mock_instance = MagicMock()
        mock_instance.get = AsyncMock(return_value=mock_response)
        mock_instance.__aenter__ = AsyncMock(return_value=mock_instance)
        mock_instance.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_instance

        client = HttpClient(cache, rl, respect_robots=False)
        asyncio.run(client.get("https://example.com", "s", headers={"Accept": "application/json"}))

        call_kwargs = mock_instance.get.call_args
        headers = call_kwargs.kwargs.get("headers", call_kwargs[1].get("headers", {}))
        assert headers["Accept"] == "application/json"
        assert headers["User-Agent"] == USER_AGENT

    @patch("jobsearch.sources.http_client.httpx.AsyncClient")
    def test_caches_fetched_response(self, mock_client_cls):
        cache = MagicMock(spec=ResponseCache)
        cache.get.return_value = None
        rl = MagicMock(spec=RateLimiter)
        rl.acquire = AsyncMock()

        mock_response = MagicMock()
        mock_response.text = "body_data"
        mock_response.raise_for_status = MagicMock()

        mock_instance = MagicMock()
        mock_instance.get = AsyncMock(return_value=mock_response)
        mock_instance.__aenter__ = AsyncMock(return_value=mock_instance)
        mock_instance.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_instance

        client = HttpClient(cache, rl, respect_robots=False)
        asyncio.run(client.get("https://example.com/data", "src", cache_category="company_pages"))

        cache.put.assert_called_once_with("https://example.com/data", "body_data", category="company_pages")

    def test_rate_limit_exceeded_raises(self):
        cache = MagicMock(spec=ResponseCache)
        cache.get.return_value = None
        rl = MagicMock(spec=RateLimiter)
        rl.acquire = AsyncMock(side_effect=RuntimeError("Rate limit exceeded"))

        client = HttpClient(cache, rl, respect_robots=False)
        with pytest.raises(RuntimeError, match="Rate limit"):
            asyncio.run(client.get("https://example.com", "s"))


# ---------------------------------------------------------------------------
# QA H4 / M6: robots.txt, retries, redirects (in-memory fake transport)
# ---------------------------------------------------------------------------

import httpx

from jobsearch.sources.http_client import RobotsDisallowedError


def _resp(url: str, status: int = 200, text: str = "", headers: dict | None = None):
    return httpx.Response(status, text=text, headers=headers or {},
                          request=httpx.Request("GET", url))


class _FakeClient:
    def __init__(self, routes: dict):
        self.routes = routes
        self.calls: list[str] = []
        self.kwargs: dict = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, url, headers=None, timeout=None):
        self.calls.append(url)
        r = self.routes[url]
        if isinstance(r, list):
            r = r.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _client(tmp_path, **kw):
    cache = ResponseCache(tmp_path / "cache", {"listings": 12, "company_pages": 48})
    return HttpClient(cache, RateLimiter(min_interval=0, max_requests=50), backoff_seconds=0, **kw)


def _run(fake, coro_fn):
    def factory(**kwargs):
        fake.kwargs = kwargs
        return fake
    with patch("jobsearch.sources.http_client.httpx.AsyncClient", side_effect=factory):
        return asyncio.run(coro_fn())


URL = "https://jobs.example.pk/jobs/pakistan/lahore"
ROBOTS = "https://jobs.example.pk/robots.txt"


class TestRobots:
    def test_allowed_path_fetched(self, tmp_path):
        fake = _FakeClient({ROBOTS: _resp(ROBOTS, text="User-agent: *\nDisallow: /people/"),
                            URL: _resp(URL, text="ok")})
        c = _client(tmp_path)
        assert _run(fake, lambda: c.get(URL, "s")) == "ok"

    def test_disallowed_path_refused(self, tmp_path):
        fake = _FakeClient({ROBOTS: _resp(ROBOTS, text="User-agent: *\nDisallow: /jobs/")})
        c = _client(tmp_path)
        with pytest.raises(RobotsDisallowedError):
            _run(fake, lambda: c.get(URL, "s"))
        assert URL not in fake.calls

    def test_robots_404_means_allowed(self, tmp_path):
        fake = _FakeClient({ROBOTS: _resp(ROBOTS, 404), URL: _resp(URL, text="ok")})
        assert _run(fake, lambda: _client(tmp_path).get(URL, "s")) == "ok"

    def test_robots_5xx_fails_safe(self, tmp_path):
        fake = _FakeClient({ROBOTS: _resp(ROBOTS, 503)})
        with pytest.raises(RobotsDisallowedError):
            _run(fake, lambda: _client(tmp_path).get(URL, "s"))

    def test_robots_unreachable_fails_safe(self, tmp_path):
        fake = _FakeClient({ROBOTS: httpx.ConnectError("down")})
        with pytest.raises(RobotsDisallowedError):
            _run(fake, lambda: _client(tmp_path).get(URL, "s"))

    def test_robots_fetched_once_per_host(self, tmp_path):
        other = URL + "/2"
        fake = _FakeClient({ROBOTS: _resp(ROBOTS, text=""), URL: _resp(URL, text="a"),
                            other: _resp(other, text="b")})
        c = _client(tmp_path)

        async def both():
            return await c.get(URL, "s"), await c.get(other, "s")

        assert _run(fake, both) == ("a", "b")
        assert fake.calls.count(ROBOTS) == 1


class TestRetriesAndRedirects:
    def test_follow_redirects_enabled(self, tmp_path):
        fake = _FakeClient({URL: _resp(URL, text="ok")})
        _run(fake, lambda: _client(tmp_path, respect_robots=False).get(URL, "s"))
        assert fake.kwargs.get("follow_redirects") is True

    def test_retries_once_on_503_then_succeeds(self, tmp_path):
        fake = _FakeClient({URL: [_resp(URL, 503), _resp(URL, text="ok")]})
        assert _run(fake, lambda: _client(tmp_path, respect_robots=False).get(URL, "s")) == "ok"
        assert fake.calls.count(URL) == 2

    def test_retries_once_on_timeout(self, tmp_path):
        fake = _FakeClient({URL: [httpx.ReadTimeout("slow"), _resp(URL, text="ok")]})
        assert _run(fake, lambda: _client(tmp_path, respect_robots=False).get(URL, "s")) == "ok"

    def test_gives_up_after_one_retry(self, tmp_path):
        fake = _FakeClient({URL: [_resp(URL, 429), _resp(URL, 429)]})
        with pytest.raises(httpx.HTTPStatusError):
            _run(fake, lambda: _client(tmp_path, respect_robots=False).get(URL, "s"))
        assert fake.calls.count(URL) == 2

    def test_no_retry_on_404(self, tmp_path):
        fake = _FakeClient({URL: [_resp(URL, 404)]})
        with pytest.raises(httpx.HTTPStatusError):
            _run(fake, lambda: _client(tmp_path, respect_robots=False).get(URL, "s"))
        assert fake.calls.count(URL) == 1

    def test_failed_response_not_cached(self, tmp_path):
        fake = _FakeClient({URL: [_resp(URL, 500), _resp(URL, 500)]})
        c = _client(tmp_path, respect_robots=False)
        with pytest.raises(httpx.HTTPStatusError):
            _run(fake, lambda: c.get(URL, "s"))
        assert c.cache.get(URL) is None

    def test_retry_after_is_capped(self, tmp_path):
        c = _client(tmp_path)
        assert c._retry_delay(_resp(URL, 429, headers={"Retry-After": "999"}), 0) == 30.0
        assert c._retry_delay(_resp(URL, 429, headers={"Retry-After": "3"}), 0) == 3.0

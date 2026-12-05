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
        return HttpClient(cache, rl)

    def test_returns_cached_response(self):
        cache = MagicMock(spec=ResponseCache)
        cache.get.return_value = '{"cached": true}'
        rl = MagicMock(spec=RateLimiter)
        rl.acquire = AsyncMock()
        client = HttpClient(cache, rl)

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

        client = HttpClient(cache, rl)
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

        client = HttpClient(cache, rl)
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

        client = HttpClient(cache, rl)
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

        client = HttpClient(cache, rl)
        asyncio.run(client.get("https://example.com/data", "src", cache_category="company_pages"))

        cache.put.assert_called_once_with("https://example.com/data", "body_data", category="company_pages")

    def test_rate_limit_exceeded_raises(self):
        cache = MagicMock(spec=ResponseCache)
        cache.get.return_value = None
        rl = MagicMock(spec=RateLimiter)
        rl.acquire = AsyncMock(side_effect=RuntimeError("Rate limit exceeded"))

        client = HttpClient(cache, rl)
        with pytest.raises(RuntimeError, match="Rate limit"):
            asyncio.run(client.get("https://example.com", "s"))

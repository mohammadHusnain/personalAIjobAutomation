"""Tests for the rate limiter."""

from __future__ import annotations

import asyncio
import time

import pytest

from jobsearch.sources.http_client import RateLimiter


def run(coro):
    """Helper to run async code in tests."""
    return asyncio.run(coro)


class TestRateLimiter:
    def test_first_request_no_wait(self):
        rl = RateLimiter(min_interval=1.0, max_requests=10)
        start = time.monotonic()
        run(rl.acquire("source_a"))
        elapsed = time.monotonic() - start
        assert elapsed < 0.1

    def test_second_request_waits(self):
        rl = RateLimiter(min_interval=0.3, max_requests=10)

        async def two_requests():
            await rl.acquire("source_a")
            start = time.monotonic()
            await rl.acquire("source_a")
            return time.monotonic() - start

        elapsed = run(two_requests())
        assert elapsed >= 0.25  # Should wait ~0.3s

    def test_different_sources_independent(self):
        rl = RateLimiter(min_interval=1.0, max_requests=10)

        async def two_sources():
            await rl.acquire("source_a")
            start = time.monotonic()
            await rl.acquire("source_b")
            return time.monotonic() - start

        elapsed = run(two_sources())
        assert elapsed < 0.1  # No wait for different source

    def test_max_requests_raises(self):
        rl = RateLimiter(min_interval=0.0, max_requests=3)

        async def exhaust():
            await rl.acquire("a")
            await rl.acquire("b")
            await rl.acquire("c")
            await rl.acquire("d")  # Should raise

        with pytest.raises(RuntimeError, match="max 3 requests"):
            run(exhaust())

    def test_requests_remaining(self):
        rl = RateLimiter(min_interval=0.0, max_requests=5)
        assert rl.requests_remaining == 5
        run(rl.acquire("a"))
        assert rl.requests_remaining == 4

    def test_reset_clears_state(self):
        rl = RateLimiter(min_interval=0.0, max_requests=2)
        run(rl.acquire("a"))
        run(rl.acquire("b"))
        assert rl.requests_remaining == 0
        rl.reset()
        assert rl.requests_remaining == 2
        run(rl.acquire("a"))  # Should not raise

"""Discovery pipeline orchestrator — fetch, normalize, dedup, persist (PRD §8)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .db import get_job_id_by_dedup_key, insert_job, upsert_source_ref
from .models import Job
from .sources import _ensure_registered
from .sources.http_client import HttpClient, RateLimiter, ResponseCache
from .sources.registry import get_enabled_adapters
from .sources.transform import raw_to_job

if TYPE_CHECKING:
    import sqlite3
    from .config import Config

logger = logging.getLogger(__name__)


@dataclass
class DiscoveryResult:
    total_fetched: int = 0
    total_new: int = 0
    total_duplicate: int = 0
    total_errors: int = 0
    source_counts: dict[str, int] = field(default_factory=dict)
    new_jobs: list[Job] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    dry_run: bool = False


def build_http_client(config: Config) -> HttpClient:
    """Shared cached, rate-limited, robots-aware HTTP client for one run."""
    ttl_config = config.settings.cache.get("ttl_hours", {"listings": 12, "company_pages": 48})
    cache = ResponseCache(config.cache_dir, ttl_config)
    rl_cfg = config.settings.rate_limit
    rate_limiter = RateLimiter(
        min_interval=rl_cfg.get("min_interval_seconds", 2.0),
        max_requests=rl_cfg.get("max_requests_per_run", 60),
    )
    return HttpClient(cache, rate_limiter)


@dataclass
class SourceHealth:
    name: str
    health: str
    listings: int = 0
    detail: str = ""


async def check_sources(config: Config, source_filter: str | None = None) -> list[SourceHealth]:
    """Fetch each enabled source once (no DB writes) and report its health."""
    http_client = build_http_client(config)
    _ensure_registered()
    adapters = {
        a.name: a for a in get_enabled_adapters(config.sources, http_client=http_client, config=config)
    }
    results: list[SourceHealth] = []
    for entry in config.sources.sources:
        if not entry.enabled or (source_filter and entry.name != source_filter):
            continue
        if entry.access_method == "browse_only":
            results.append(SourceHealth(entry.name, "browse-only", detail="manual search; no requests"))
            continue
        adapter = adapters.get(entry.name)
        if adapter is None:
            results.append(SourceHealth(entry.name, "not configured",
                                        detail="no usable company boards in sources.yaml"))
            continue
        try:
            listings = await adapter.fetch()
        except Exception as exc:
            results.append(SourceHealth(entry.name, "failed", detail=str(exc)[:200]))
            continue
        warnings = adapter.take_warnings()
        health = "ok" if listings else "empty"
        if warnings and listings:
            health = "degraded"
        results.append(SourceHealth(entry.name, health, len(listings), "; ".join(warnings)[:200]))
    return results


async def run_discovery(
    config: Config,
    conn: sqlite3.Connection,
    source_filter: str | None = None,
    dry_run: bool = False,
) -> DiscoveryResult:
    """Run the full discovery pipeline: fetch -> normalize -> dedup -> persist."""
    result = DiscoveryResult(dry_run=dry_run)
    http_client = build_http_client(config)

    _ensure_registered()

    adapters = get_enabled_adapters(
        config.sources, http_client=http_client, config=config,
    )

    if source_filter:
        adapters = [a for a in adapters if a.name == source_filter]
        if not adapters:
            result.errors.append(f"No adapter found for source '{source_filter}'")
            result.total_errors = 1
            return result

    all_raw = []
    for adapter in adapters:
        try:
            listings = await adapter.fetch()
            all_raw.extend(listings)
            result.source_counts[adapter.name] = len(listings)
            logger.info("Source '%s': fetched %d listings", adapter.name, len(listings))
        except Exception as exc:
            msg = f"Source '{adapter.name}' failed: {exc}"
            result.errors.append(msg)
            result.total_errors += 1
            logger.warning(msg, exc_info=True)
        take = getattr(adapter, "take_warnings", None)
        if callable(take):
            warnings = take()
            if isinstance(warnings, list):
                result.warnings.extend(f"{adapter.name}: {w}" for w in warnings)

    result.total_fetched = len(all_raw)

    seen_in_run: set[str] = set()
    for raw in all_raw:
        try:
            job = raw_to_job(raw)
            existing_id = get_job_id_by_dedup_key(conn, job.dedup_key)
            if existing_id is not None:
                result.total_duplicate += 1
                if not dry_run and job.source_url:
                    upsert_source_ref(
                        conn, existing_id, job.source, job.source_url, job.discovered_at,
                    )
            elif dry_run:
                if job.dedup_key in seen_in_run:
                    result.total_duplicate += 1
                else:
                    seen_in_run.add(job.dedup_key)
                    result.total_new += 1
                    result.new_jobs.append(job)
            else:
                inserted = insert_job(conn, job)
                if inserted:
                    upsert_source_ref(
                        conn, job.job_id, job.source,
                        job.source_url, job.discovered_at,
                    )
                    result.total_new += 1
                    result.new_jobs.append(job)
                else:
                    result.total_duplicate += 1
        except Exception as exc:
            msg = f"Transform/persist failed for {raw.source_name} listing: {exc}"
            result.errors.append(msg)
            result.total_errors += 1
            logger.warning(msg, exc_info=True)

    return result

"""Discovery pipeline orchestrator — fetch, normalize, dedup, persist (PRD §8)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Callable

from .db import (
    apply_job_update, find_existing_job, get_job, insert_job, mark_verified, set_job_eligibility,
    upsert_source_ref,
)
from .eligibility import ELIGIBLE, REJECTED, UNVERIFIED, classify_date, evaluate, is_strict
from .models import Job, JobStatus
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
    # Listings dropped by the strict eligibility rules (never stored), counted once each by the
    # first rule they failed (role, location, experience); details lists "title @ company: reason".
    filtered: dict[str, int] = field(default_factory=dict)
    filtered_details: list[str] = field(default_factory=list)
    total_unverified: int = 0
    # Already-known postings (total_duplicate) split into changed-at-source vs unchanged.
    total_updated: int = 0
    total_unchanged: int = 0
    failed_sources: list[str] = field(default_factory=list)

    @property
    def total_filtered(self) -> int:
        return sum(self.filtered.values())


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


RECHECK_STATUSES = (JobStatus.New.value, JobStatus.Unverified.value)


@dataclass
class RecheckResult:
    checked: int = 0
    to_new: int = 0
    to_unverified: int = 0
    to_ineligible: int = 0
    unchanged: int = 0
    changes: list[str] = field(default_factory=list)  # "status -> status: title @ company (reason)"


def recheck_jobs(config: Config, conn: sqlite3.Connection, dry_run: bool = False) -> RecheckResult:
    """Re-apply the strict eligibility rules to stored jobs in New or Unverified status.

    Jobs further along (Shortlisted, Preparing, Approved, Applied, ...) and their application
    history are never touched. Nothing is deleted: failing jobs become Ineligible (logged).
    """
    from .db import list_jobs
    from .tracker import transition_job

    result = RecheckResult()
    jobs = [j for s in RECHECK_STATUSES for j in list_jobs(conn, status=s, limit=1_000_000)]
    for job in jobs:
        result.checked += 1
        # Age doesn't change status (the date window hides old jobs); an unknown date does.
        verdict = evaluate(job, config, check_date=False)
        date_decision, date_reason = classify_date(job, config)
        if verdict.decision == ELIGIBLE and date_decision == UNVERIFIED:
            verdict.decision = UNVERIFIED
            verdict.unverified.append(("date", date_reason))
        target = {REJECTED: JobStatus.Ineligible.value, UNVERIFIED: JobStatus.Unverified.value}.get(
            verdict.decision, JobStatus.New.value)
        if not dry_run:
            from .scoring import job_experience_months
            set_job_eligibility(conn, job.job_id, role_family=verdict.category,
                                location_class=verdict.location_class,
                                reason=verdict.summary or "passes all eligibility rules",
                                experience_months=job_experience_months(job),
                                pre_score=_safe_pre_score(job, config))
        if target == job.status:
            result.unchanged += 1
            continue
        reason = verdict.summary or "passes all eligibility rules"
        result.changes.append(f"{job.status} -> {target}: {job.title} @ {job.company} ({reason})")
        if target == JobStatus.Ineligible.value:
            result.to_ineligible += 1
        elif target == JobStatus.Unverified.value:
            result.to_unverified += 1
        else:
            result.to_new += 1
        if not dry_run:
            transition_job(conn, job.job_id, target, note=f"eligibility: {reason}"[:500])
    return result


async def run_discovery(
    config: Config,
    conn: sqlite3.Connection,
    source_filter: str | None = None,
    dry_run: bool = False,
    *,
    now: datetime | None = None,
    on_source_done: Callable[[str, bool, str], None] | None = None,
) -> DiscoveryResult:
    """Run the full discovery pipeline: fetch -> normalize -> filter -> dedup -> insert/update.

    Known postings (same source id, canonical URL or company|title|location key) are never
    inserted again: they are marked verified and, if the source changed them, updated with the
    old values kept in job_changes. on_source_done(name, ok, error) is called per source.
    """
    now = now or datetime.now(timezone.utc)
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
        ok, error = True, ""
        try:
            listings = await adapter.fetch()
            all_raw.extend(listings)
            result.source_counts[adapter.name] = len(listings)
            logger.info("Source '%s': fetched %d listings", adapter.name, len(listings))
        except Exception as exc:
            ok, error = False, str(exc)
            msg = f"Source '{adapter.name}' failed: {exc}"
            result.errors.append(msg)
            result.failed_sources.append(adapter.name)
            result.total_errors += 1
            logger.warning(msg, exc_info=True)
        take = getattr(adapter, "take_warnings", None)
        if callable(take):
            warnings = take()
            if isinstance(warnings, list):
                result.warnings.extend(f"{adapter.name}: {w}" for w in warnings)
        if on_source_done is not None:
            on_source_done(adapter.name, ok, error)

    result.total_fetched = len(all_raw)

    strict = is_strict(config)
    tz_name = getattr(config.settings, "timezone", "Asia/Karachi")
    if not isinstance(tz_name, str):
        tz_name = "Asia/Karachi"
    now_iso = now.isoformat()
    seen_in_run: set[str] = set()
    for raw in all_raw:
        try:
            job = raw_to_job(raw, tz_name, now_iso)
            keys = {f"id:{job.source}:{job.source_job_id}" if job.source_job_id else "",
                    f"url:{job.canonical_url}" if job.canonical_url else "", f"key:{job.dedup_key}"} - {""}

            existing = find_existing_job(conn, source=job.source, source_job_id=job.source_job_id,
                                         canonical_url=job.canonical_url, dedup_key=job.dedup_key)
            if existing is not None:
                result.total_duplicate += 1
                if not dry_run:
                    _update_existing(conn, config, existing, job, now_iso, result)
                continue
            if dry_run and keys & seen_in_run:
                result.total_duplicate += 1
                continue

            verdict = evaluate(job, config, now) if strict else None
            if verdict is not None:
                if verdict.decision == REJECTED:
                    kind, reason = verdict.rejections[0]
                    result.filtered[kind] = result.filtered.get(kind, 0) + 1
                    result.filtered_details.append(f"{job.title} @ {job.company}: {reason}")
                    continue
                _apply_verdict(job, verdict, config)
                if verdict.decision == UNVERIFIED:
                    job.status = JobStatus.Unverified.value

            if dry_run:
                seen_in_run |= keys
                result.total_new += 1
                result.total_unverified += job.status == JobStatus.Unverified.value
                result.new_jobs.append(job)
                continue
            if insert_job(conn, job):
                upsert_source_ref(conn, job.job_id, job.source, job.source_url, job.discovered_at)
                result.total_new += 1
                result.total_unverified += job.status == JobStatus.Unverified.value
                result.new_jobs.append(job)
            else:  # lost a race with another writer: the posting is already stored
                result.total_duplicate += 1
        except Exception as exc:
            msg = f"Transform/persist failed for {raw.source_name} listing: {exc}"
            result.errors.append(msg)
            result.total_errors += 1
            logger.warning(msg, exc_info=True)

    return result


def _apply_verdict(job: Job, verdict: Any, config: Config) -> None:
    from .scoring import job_experience_months
    job.role_family = verdict.category
    job.country_eligibility = verdict.location_class
    job.eligibility_reason = verdict.summary or "passes all eligibility rules"
    job.experience_months = job_experience_months(job)
    job.pre_score = _safe_pre_score(job, config)


def _safe_pre_score(job: Job, config: Config) -> float | None:
    """Pre-score for SQL sorting; None if the profile can't be scored (it's then computed later)."""
    from .scoring import compute_pre_score
    try:
        return compute_pre_score(job, config)
    except Exception:  # incomplete profile config must not block storing a job
        return None


def _update_existing(
    conn: sqlite3.Connection, config: Config, existing: Job, fresh: Job, now_iso: str,
    result: DiscoveryResult,
) -> None:
    """Seen again: verify, record the extra source link, apply changes with history."""
    from .tracker import transition_job
    mark_verified(conn, existing.job_id, now_iso)
    if fresh.source_url:
        upsert_source_ref(conn, existing.job_id, fresh.source, fresh.source_url, now_iso)
    changed = apply_job_update(conn, existing, fresh, now_iso)
    if not changed:
        result.total_unchanged += 1
        return
    result.total_updated += 1
    updated = get_job(conn, existing.job_id)
    if updated is None or not is_strict(config):
        return
    # Re-check the rules on the new content. Age is handled by the date window at query time.
    verdict = evaluate(updated, config, check_date=False)
    from .scoring import job_experience_months
    set_job_eligibility(conn, updated.job_id, role_family=verdict.category,
                        location_class=verdict.location_class,
                        reason=verdict.summary or "passes all eligibility rules",
                        experience_months=job_experience_months(updated),
                        pre_score=_safe_pre_score(updated, config))
    target = {REJECTED: JobStatus.Ineligible.value, UNVERIFIED: JobStatus.Unverified.value}.get(
        verdict.decision, JobStatus.New.value)
    if updated.status in RECHECK_STATUSES and target != updated.status:
        transition_job(conn, updated.job_id, target,
                       note=f"eligibility after source update ({', '.join(changed)}): "
                            f"{verdict.summary or 'passes all rules'}"[:500])

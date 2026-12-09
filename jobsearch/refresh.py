"""One refresh = one discovery pass with a cross-process lock, per-source status and a run record.

Used by the scheduled task (python -m jobsearch refresh), the CLI and the web app's
"Refresh jobs" button, so every trigger shares the same rules, lock and rate limits.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Callable
from zoneinfo import ZoneInfo

from .db import (
    acquire_refresh_run, finish_refresh_run, get_connection, heartbeat_refresh_run,
    list_refresh_runs, list_source_refresh_status, migrate, record_source_attempt,
)
from .discovery import DiscoveryResult, run_discovery

if TYPE_CHECKING:
    from .config import Config

logger = logging.getLogger(__name__)

TRIGGERS = ("scheduled", "manual", "cli")
HEARTBEAT_SECONDS = 30        # a running refresh proves it is alive this often
DEFAULT_LEASE_MINUTES = 3     # no heartbeat for this long: the run died (app closed, crash)
MAX_RUN_MINUTES = 30          # no refresh may hold the lock longer than this


def lease_minutes(config: Config) -> int:
    refresh = config.settings.refresh if isinstance(config.settings.refresh, dict) else {}
    try:
        return max(1, int(refresh.get("lease_minutes", DEFAULT_LEASE_MINUTES)))
    except (TypeError, ValueError):
        return DEFAULT_LEASE_MINUTES


class _Heartbeat:
    """Keeps a run's heartbeat fresh from a background thread, so a slow source (minutes of
    polite, rate-limited fetching) never looks like a dead process. Own connection; stops with
    the run."""

    def __init__(self, config: Config, run_id: int, now_fn: Callable[[], datetime]):
        self._config, self._run_id, self._now_fn = config, run_id, now_fn
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name=f"refresh-heartbeat-{run_id}", daemon=True)

    def _loop(self) -> None:
        while not self._stop.wait(HEARTBEAT_SECONDS):
            try:
                conn = get_connection(self._config.db_path)
                try:
                    heartbeat_refresh_run(conn, self._run_id, self._now_fn())
                finally:
                    conn.close()
            except Exception:  # a missed beat is harmless; the next one retries
                logger.debug("refresh heartbeat failed", exc_info=True)

    def __enter__(self) -> "_Heartbeat":
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._thread.join(timeout=5)
BUSY, SUCCESS, PARTIAL, FAILED = "busy", "success", "partial", "failed"


@dataclass
class RefreshOutcome:
    status: str                      # success | partial | failed | busy
    run_id: int | None = None
    summary: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    result: DiscoveryResult | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("result", None)
        return d


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def summarize(result: DiscoveryResult) -> dict[str, Any]:
    return {
        "fetched": result.total_fetched,
        "new": result.total_new,
        "new_unverified": result.total_unverified,
        "updated": result.total_updated,
        "unchanged": result.total_unchanged,
        "filtered": result.total_filtered,
        "filtered_by_rule": dict(sorted(result.filtered.items())),
        "source_counts": result.source_counts,
        "failed_sources": result.failed_sources,
        "errors": result.errors[:10],
        "warnings": result.warnings[:10],
    }


def run_refresh(
    config: Config,
    trigger: str = "manual",
    *,
    source_filter: str | None = None,
    now_fn: Callable[[], datetime] = _utcnow,
    discovery: Callable[..., Any] | None = None,
) -> RefreshOutcome:
    """Run one refresh unless another is already running (any process). Never raises for
    source failures; each source fails independently and is recorded."""
    if trigger not in TRIGGERS:
        raise ValueError(f"unknown trigger {trigger!r}")
    lease = lease_minutes(config)
    conn = get_connection(config.db_path)
    try:
        migrate(conn)
        run_id = acquire_refresh_run(conn, trigger, now_fn(), lease_minutes=lease,
                                     max_run_minutes=MAX_RUN_MINUTES)
        if run_id is None:
            logger.info("refresh (%s) skipped: another refresh is running", trigger)
            return RefreshOutcome(status=BUSY, error="another refresh is already running")

        def on_source_done(name: str, ok: bool, error: str) -> None:
            at = now_fn()
            record_source_attempt(conn, name, at.isoformat(), ok=ok, error=error)
            heartbeat_refresh_run(conn, run_id, at)

        try:
            discover = discovery or run_discovery  # looked up per call (patchable in tests)
            with _Heartbeat(config, run_id, now_fn):
                result = asyncio.run(discover(config, conn, source_filter=source_filter, now=now_fn(),
                                               on_source_done=on_source_done))
        except Exception as exc:  # unexpected: record it, never leave the run 'running'
            logger.exception("refresh %s failed", run_id)
            finish_refresh_run(conn, run_id, FAILED, "{}", str(exc), now_fn())
            return RefreshOutcome(status=FAILED, run_id=run_id, error=str(exc))

        attempted = len(result.source_counts) + len(result.failed_sources)
        if result.failed_sources and len(result.failed_sources) >= attempted:
            status = FAILED
        elif result.failed_sources or result.total_errors:
            status = PARTIAL
        else:
            status = SUCCESS
        summary = summarize(result)
        finish_refresh_run(conn, run_id, status, json.dumps(summary), "; ".join(result.errors)[:2000],
                           now_fn())
        logger.info("refresh %s (%s) %s: %s", run_id, trigger, status, summary)
        return RefreshOutcome(status=status, run_id=run_id, summary=summary,
                              error="; ".join(result.errors)[:500], result=result)
    finally:
        conn.close()


# ---------------------------------------------------------------------------- schedule maths

def next_run_after(config: Config, now: datetime | None = None) -> datetime:
    """Next slot of the fixed schedule (00:00, 02:00, ... in the configured timezone), UTC."""
    tz = ZoneInfo(config.settings.timezone)
    hours = interval_hours(config)
    local = (now or _utcnow()).astimezone(tz)
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    elapsed = (local - midnight).total_seconds()
    slot = int(elapsed // (hours * 3600)) + 1
    return (midnight + timedelta(hours=hours * slot)).astimezone(timezone.utc)


def interval_hours(config: Config) -> int:
    value = config.settings.refresh.get("interval_hours", 2) if isinstance(
        config.settings.refresh, dict) else 2
    value = int(value)
    if value < 1 or 24 % value:
        raise ValueError("refresh.interval_hours must divide 24 (1, 2, 3, 4, 6, 8, 12 or 24)")
    return value


def refresh_status(config: Config, now: datetime | None = None) -> dict[str, Any]:
    """What the UI shows: running run, last finished run, per-source health, next slot."""
    now = now or _utcnow()
    conn = get_connection(config.db_path)
    try:
        migrate(conn)
        runs = list_refresh_runs(conn, limit=20)
        sources = list_source_refresh_status(conn)
    finally:
        conn.close()
    cutoff = (now - timedelta(minutes=lease_minutes(config))).isoformat()
    too_old = (now - timedelta(minutes=MAX_RUN_MINUTES)).isoformat()
    running = next((r for r in runs if r["status"] == "running" and r["heartbeat_at"] >= cutoff
                    and r["started_at"] >= too_old), None)
    finished = [r for r in runs if r["status"] not in ("running",)]
    last = finished[0] if finished else None
    last_success = next((r for r in finished if r["status"] in (SUCCESS, PARTIAL)), None)
    for r in (last, running):
        if r is not None and isinstance(r.get("summary"), str):
            try:
                r["summary"] = json.loads(r["summary"]) if r["summary"] else {}
            except ValueError:
                r["summary"] = {}
    stale = True
    if last_success:
        finished_at = datetime.fromisoformat(last_success["finished_at"])
        stale = now - finished_at > timedelta(hours=interval_hours(config) * 1.25)
    return {
        "running": running,
        "last_run": last,
        "last_success_at": last_success["finished_at"] if last_success else "",
        "stale": stale,
        "next_run_at": next_run_after(config, now).isoformat(),
        "interval_hours": interval_hours(config),
        "timezone": config.settings.timezone,
        "sources": sources,
    }

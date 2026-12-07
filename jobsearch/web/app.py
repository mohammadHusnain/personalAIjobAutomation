"""Local web UI: JSON API over the existing pipeline + the built React app.

Bound to 127.0.0.1 only. State-changing requests must carry the X-Jobsearch header and
come from a localhost origin (blocks cross-site requests); the Host header must be local
(blocks DNS rebinding). Every gated action goes through application.py, exactly as the CLI.
"""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import logging
import mimetypes
import re
from collections import OrderedDict
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, urlsplit

from flask import Flask, g, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from ..application import (
    ApprovalError, approve_pack, build_pack, cover_note_ready, mark_due_follow_ups,
    pack_dir_for, record_application,
)
from ..config import Config
from ..db import (
    count_by_status, get_application, get_company, get_connection, get_evaluation, get_job,
    get_job_sources, get_status_log, list_companies, list_jobs, list_ranked_jobs, list_source_health,
    list_job_changes, list_source_refresh_status, list_stale_or_unevaluated_jobs, migrate,
    EXPERIENCE_BUCKETS, SAVED_FILTERS, listing_breakdown, VISITED_FILTERS, count_unevaluated_jobs,
    get_saved_at, get_visit, get_visits, list_refresh_runs, recent_visits_and_saves, save_job,
    unsave_job,
    recent_status_changes, record_source_health, record_visit, search_jobs, search_jobs_page, upsert_company,
)
from ..discovery import check_sources
from ..manual import ManualJobError, add_job
from ..refresh import BUSY, refresh_status, run_refresh
from ..scheduler_windows import status as scheduler_status
from ..evaluation import export_eval_batch, import_eval_results, parse_eval_text
from ..models import Company, FitBand, Job, JobStatus
from ..reporting import build_daily_report, build_weekly_report, write_report
from ..eligibility import CATEGORIES, LOCATION_CLASSES
from ..scoring import check_hard_blockers, compute_pre_score
from ..sources.normalize import validate_url
from ..sources.rozee import manual_search_urls
from ..tracker import (
    GATED_STATUSES, VALID_TRANSITIONS, GatedTransitionError, InvalidTransitionError,
    canonical_status, transition_job,
)
from .tasks import TaskRunner

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent / "static"

_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_LOCAL_HOSTS = {"127.0.0.1", "localhost"}
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
MAX_COVER_NOTE_CHARS = 20_000
MAX_IMPORT_CHARS = 2_000_000
MAX_NOTE_CHARS = 2_000
DATE_WINDOWS = (1, 7, 14, 21, 30)   # days; 1 = last 24 hours. Nothing older than 30 is ever listed.
MAX_PAGE_SIZE = 100
# Jobs that failed the role / experience / location / date rules. They keep their history and
# detail page, but the Jobs list never shows them, whatever the filters.
NEVER_LISTED = (JobStatus.Ineligible.value,)
NEW_JOB_HOURS = 24   # a job counts as new for 24 hours after it was first found

_DIMENSIONS = [
    ("role_fit", "Role fit"), ("experience_fit", "Experience fit"),
    ("technical_fit", "Technical fit"), ("location_fit", "Location fit"),
    ("seniority_fit", "Seniority fit"), ("freshness_evidence", "Freshness"),
    ("company_quality", "Company quality"),
]
_PIPELINE = [
    JobStatus.Preparing, JobStatus.Approved, JobStatus.SubmissionUnconfirmed, JobStatus.Applied,
    JobStatus.FollowUpDue, JobStatus.Interview, JobStatus.Offer, JobStatus.Rejected,
    JobStatus.Withdrawn,
]


class ApiError(Exception):
    def __init__(self, status: int, message: str, details: list[str] | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.details = details or []


def _json_obj(text: Any) -> dict[str, Any]:
    """Parse a stored JSON object; anything else becomes {}."""
    if isinstance(text, dict):
        return text
    try:
        value = json.loads(text or "{}")
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _split(text: str | None, sep: str = "|") -> list[str]:
    return [p.strip() for p in (text or "").split(sep) if p.strip()]


def _text(body: dict[str, Any], key: str, max_len: int = MAX_NOTE_CHARS) -> str:
    value = body.get(key, "")
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ApiError(400, f"'{key}' must be text")
    if len(value) > max_len:
        raise ApiError(400, f"'{key}' is too long (max {max_len} characters)")
    return value.strip()


def create_app(config: Config) -> Flask:
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = MAX_IMPORT_CHARS * 2
    app.json.sort_keys = False
    tasks = TaskRunner()
    app.extensions["jobsearch_tasks"] = tasks

    conn0 = get_connection(config.db_path)
    migrate(conn0)
    conn0.close()

    # ------------------------------------------------------------------ plumbing

    def db():
        if "db" not in g:
            g.db = get_connection(config.db_path)
        return g.db

    @app.teardown_appcontext
    def _close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    @app.before_request
    def _guard():
        host = urlsplit(f"//{request.host}").hostname or ""
        if host not in _LOCAL_HOSTS:
            return jsonify(error="Forbidden host"), 403
        if request.method not in _SAFE_METHODS:
            origin = request.headers.get("Origin")
            if origin and urlsplit(origin).hostname not in _LOCAL_HOSTS:
                return jsonify(error="Cross-site request blocked"), 403
            if request.headers.get("X-Jobsearch") != "1":
                return jsonify(error="Missing X-Jobsearch header"), 403
        return None

    @app.errorhandler(ApiError)
    def _api_error(exc: ApiError):
        return jsonify(error=exc.message, details=exc.details), exc.status

    @app.errorhandler(HTTPException)
    def _http_error(exc: HTTPException):
        if request.path.startswith("/api/"):
            return jsonify(error=exc.description or exc.name), exc.code
        return exc

    @app.errorhandler(Exception)
    def _unexpected(exc: Exception):
        logger.exception("Unhandled API error")
        return jsonify(error="Internal error; see data/logs/jobsearch.log"), 500

    def body() -> dict[str, Any]:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ApiError(400, "Expected a JSON object body")
        return data

    def job_or_404(job_id: str) -> Job:
        if not _JOB_ID_RE.match(job_id):
            raise ApiError(404, "Job not found")
        job = get_job(db(), job_id)
        if job is None:
            raise ApiError(404, "Job not found")
        return job

    def gated(action: Callable[[], Any]) -> Any:
        try:
            return action()
        except (GatedTransitionError, InvalidTransitionError, ApprovalError) as exc:
            raise ApiError(409, str(exc)) from exc
        except ValueError as exc:
            raise ApiError(404 if "not found" in str(exc).lower() else 400, str(exc)) from exc

    # ------------------------------------------------------------------ serializers

    # Hard blockers depend only on the job's own fields and this app's (fixed) config, so the
    # result is cached under a hash of exactly those fields: any change at the source gives a new
    # key, so a stale answer is never served. Bounded LRU; per app instance (per config).
    blocker_cache: "OrderedDict[tuple[str, str], list[str]]" = OrderedDict()

    def blockers_for(job: Job) -> list[str]:
        fingerprint = hashlib.sha1("\x1f".join(str(v) for v in (
            job.title, job.location, job.description_summary, job.experience_range, job.work_mode,
            job.country_eligibility, job.role_family, job.key_skills,
        )).encode("utf-8", "replace")).hexdigest()
        key = (job.job_id, fingerprint)
        hit = blocker_cache.get(key)
        if hit is not None:
            blocker_cache.move_to_end(key)
            return list(hit)
        result = check_hard_blockers(job, config)
        blocker_cache[key] = result
        if len(blocker_cache) > 5000:
            blocker_cache.popitem(last=False)
        return list(result)

    def list_item(row: dict[str, Any]) -> dict[str, Any]:
        job = Job.from_row(row)
        scored = row.get("total_score") is not None
        blockers = _split(row.get("hard_blockers")) if scored else blockers_for(job)
        return {
            "job_id": job.job_id, "title": job.title, "company": job.company,
            "location": job.location, "work_mode": job.work_mode,
            "experience_range": job.experience_range, "salary": job.salary,
            "posted_date": job.posted_date, "discovered_at": job.discovered_at,
            "source": job.source, "status": job.status,
            "role_family": job.role_family, "location_class": job.country_eligibility,
            "official_job_url": job.official_job_url, "application_url": job.application_url,
            "score": row.get("total_score") if scored else None,
            "band": row.get("fit_band") if scored else None,
            "pre_score": job.pre_score if job.pre_score is not None else compute_pre_score(job, config),
            "blockers": blockers,
            "posted_at": job.posted_at, "posted_precision": job.posted_precision,
            "last_verified_at": job.last_verified_at, "source_job_id": job.source_job_id,
            "is_new": bool(job.discovered_at) and job.discovered_at >= new_since(),
            **visit_fields(row),
            "saved": bool(row.get("saved_at")), "saved_at": row.get("saved_at") or "",
        }

    def listed_filters() -> dict[str, Any]:
        """Eligible jobs exactly as the Jobs list shows them by default: last 30 days, active
        statuses only, hard caps applied. Used for dashboard numbers so they always match."""
        return dict(include_inactive=False, posted_since=window_start(max(DATE_WINDOWS)),
                    max_experience_months=max_experience(), exclude_statuses=NEVER_LISTED)

    def listed_jobs(limit: int, sort: str = "score") -> tuple[list[dict[str, Any]], dict[str, int]]:
        return search_jobs_page(db(), new_since=new_since(), sort=sort, limit=limit, **listed_filters())

    def visit_fields(visit: dict[str, Any] | None) -> dict[str, Any]:
        count = int((visit or {}).get("visit_count") or 0)
        return {"visited": count > 0, "visit_count": count,
                "first_visited_at": (visit or {}).get("first_visited_at") or "",
                "last_visited_at": (visit or {}).get("last_visited_at") or ""}

    def new_since() -> str:
        return (datetime.now(timezone.utc) - timedelta(hours=NEW_JOB_HOURS)).isoformat(timespec="seconds")

    def source_labels(names: list[str]) -> dict[str, str]:
        display = {s.name: s.display_name for s in config.sources.sources}
        display["manual"] = "Added by link"
        return {n: display.get(n, n) for n in names}

    def max_experience() -> float:
        configured = config.settings.filters.get("experience_months_max", 24)
        return min(float(configured), 24.0) if isinstance(configured, (int, float)) else 24.0

    def job_detail(job: Job) -> dict[str, Any]:
        conn = db()
        ev = get_evaluation(conn, job.job_id)
        app_row = get_application(conn, job.job_id)
        company = get_company(conn, job.company)
        pack_dir = pack_dir_for(config, job.job_id)
        cover = pack_dir / "cover_note.md"
        evaluation = None
        if ev:
            evaluation = {
                **ev.to_dict(),
                "dimensions": [{"key": k, "label": label, "score": getattr(ev, k)}
                               for k, label in _DIMENSIONS],
                "hard_blockers": _split(ev.hard_blockers),
            }
        return {
            "job": job.to_dict(),
            "pre_score": compute_pre_score(job, config),
            "blockers": evaluation["hard_blockers"] if evaluation else check_hard_blockers(job, config),
            "evaluation": evaluation,
            "application": app_row.to_dict() if app_row else None,
            "history": [e.to_dict() for e in get_status_log(conn, job.job_id)],
            "changes": list_job_changes(conn, job.job_id),
            "visit": visit_fields(get_visit(conn, job.job_id)),
            "saved_at": get_saved_at(conn, job.job_id),
            "sources": get_job_sources(conn, job.job_id),
            "company": company.to_dict() if company else None,
            "allowed_transitions": sorted(
                VALID_TRANSITIONS.get(job.status, set()) - GATED_STATUSES),
            "pack": {
                "exists": pack_dir.exists(),
                "cover_note": cover.read_text(encoding="utf-8") if cover.exists() else "",
                "cover_note_ready": cover_note_ready(config, job.job_id),
            },
        }

    # ------------------------------------------------------------------ overview

    @app.get("/api/summary")
    def summary():
        conn = db()
        counts = count_by_status(conn)
        total = sum(counts.values())
        unscored = count_unevaluated_jobs(conn, status=JobStatus.New.value)
        open_statuses = {JobStatus.New.value, JobStatus.Shortlisted.value}
        cutoff = window_start(max(DATE_WINDOWS))
        ranked = [(j, e) for j, e in list_ranked_jobs(conn, limit=500)
                  if j.status in open_statuses and j.posted_at and j.posted_at >= cutoff]
        high = sum(1 for _, e in ranked if e.fit_band == FitBand.HIGH.value)
        applied_like = sum(counts.get(s.value, 0) for s in (
            JobStatus.Applied, JobStatus.FollowUpDue, JobStatus.Interview, JobStatus.Offer))
        last = conn.execute("SELECT MAX(discovered_at) FROM jobs").fetchone()[0] or ""
        top_visits = get_visits(conn, [j.job_id for j, _ in ranked[:8]])
        return jsonify(
            total=total,
            counts=counts,
            unscored=unscored,
            high_priority=high,
            awaiting_approval=counts.get(JobStatus.Preparing.value, 0),
            ready_to_apply=counts.get(JobStatus.Approved.value, 0),
            applied=applied_like,
            follow_ups_due=counts.get(JobStatus.FollowUpDue.value, 0),
            last_discovered_at=last,
            top=[{"job_id": j.job_id, "title": j.title, "company": j.company,
                  "location": j.location, "score": e.total_score, "band": e.fit_band,
                  "status": j.status, "location_class": j.country_eligibility,
                  "visited": j.job_id in top_visits}
                 for j, e in ranked[:8]],
            unverified=counts.get(JobStatus.Unverified.value, 0),
            recent=recent_status_changes(conn, limit=12),
            statuses=[s.value for s in JobStatus],
            **overview(conn),
        )

    def overview(conn) -> dict[str, Any]:
        """Dashboard figures from real rows: listed eligible jobs (same rules as the Jobs list),
        their distribution, the most recently found ones, and a merged activity feed."""
        recent_rows, totals = listed_jobs(limit=6, sort="discovered")
        dist = listing_breakdown(conn, **listed_filters()) if totals["total"] else {
            "role": {}, "source": {}, "location": {}, "experience": {}}
        activity = [{"kind": a["kind"], "at": a["at"], "job_id": a["job_id"], "title": a["title"],
                     "company": a["company"], "detail": f"opened {a['n']}×" if a["kind"] == "visit" else "saved"}
                    for a in recent_visits_and_saves(conn, limit=12)]
        activity += [{"kind": "status", "at": c["at"], "job_id": c["job_id"], "title": c["title"],
                      "company": c["company"], "detail": f"{c['from_status']} → {c['to_status']}"}
                     for c in recent_status_changes(conn, limit=40)
                     # automatic rejections would flood the feed with jobs that are never listed
                     if c["to_status"] != JobStatus.Ineligible.value][:12]
        for run in list_refresh_runs(conn, limit=6):
            summary = _json_obj(run.get("summary"))
            activity.append({"kind": "refresh", "at": run.get("finished_at") or run["started_at"],
                             "job_id": "", "title": "", "company": "",
                             "detail": f"{run['status']} · {summary.get('new', 0)} new, "
                                       f"{summary.get('updated', 0)} updated"})
        activity.sort(key=lambda a: a["at"] or "", reverse=True)
        return {
            "eligible": totals["total"], "new_24h": totals["new"], "visited": totals["visited"],
            "unvisited": totals["total"] - totals["visited"], "saved": totals["saved"],
            "distribution": dist,
            "source_labels": source_labels(sorted(dist["source"])),
            "recent_jobs": [list_item(r) for r in recent_rows],
            "activity": activity[:10],
        }

    # ------------------------------------------------------------------ jobs

    def window_start(days: int) -> str:
        """UTC ISO cutoff for a 'posted within the last N days' window (N=1 is 24 hours)."""
        return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")

    def _int_arg(name: str, default: int, low: int, high: int) -> int:
        raw = request.args.get(name)
        if raw in (None, ""):
            return default
        try:
            value = int(raw)
        except ValueError as exc:
            raise ApiError(400, f"{name} must be a whole number") from exc
        return min(max(value, low), high)

    @app.get("/api/jobs")
    def jobs():
        args = request.args
        status = canonical_status(args["status"]) if args.get("status") else None
        default_window = int(config.settings.refresh.get("default_window_days", 1)) \
            if isinstance(config.settings.refresh, dict) else 1
        within = _int_arg("posted_within", default_window, 1, max(DATE_WINDOWS))
        if within not in DATE_WINDOWS:
            within = min(w for w in DATE_WINDOWS if w >= within)
        # "Needs check" lists jobs that could not be verified (often: unknown posting date),
        # so no date window applies there; every other view is limited to <= 30 days.
        posted_since = None if status == JobStatus.Unverified.value else window_start(within)
        page = _int_arg("page", 1, 1, 10_000)
        page_size = _int_arg("page_size", 25, 1, MAX_PAGE_SIZE)
        rows, counts = search_jobs_page(
            db(),
            status=status,
            band=args.get("band") or None,
            source=args.get("source") or None,
            query=(args.get("q") or "").strip()[:100] or None,
            include_inactive=args.get("hide_inactive") != "1",
            location_class=args.get("location_class") if args.get("location_class") in LOCATION_CLASSES
            else None,
            posted_since=posted_since,
            role_family=args.get("role_family") if args.get("role_family") in CATEGORIES else None,
            experience=args.get("experience") if args.get("experience") in EXPERIENCE_BUCKETS else None,
            visited=args.get("visited") if args.get("visited") in VISITED_FILTERS else None,
            saved=args.get("saved") if args.get("saved") in SAVED_FILTERS else None,
            max_experience_months=max_experience(),   # hard caps: no filter combination bypasses
            exclude_statuses=NEVER_LISTED,             # them (rejected roles stay out of every view)
            new_since=new_since(),
            sort=args.get("sort", "score"),
            limit=page_size,
            offset=(page - 1) * page_size,
        )
        sources = [r[0] for r in db().execute(
            "SELECT DISTINCT source FROM jobs WHERE source != '' ORDER BY source").fetchall()]
        return jsonify(items=[list_item(r) for r in rows], total=counts["total"],
                       new_count=counts["new"], visited_count=counts["visited"],
                       saved_count=counts["saved"],
                       source_labels=source_labels(sources), page=page,
                       page_size=page_size, posted_within=within if posted_since else None,
                       date_windows=list(DATE_WINDOWS), sources=sources,
                       statuses=[s.value for s in JobStatus if s.value not in NEVER_LISTED],
                       bands=[b.value for b in FitBand])

    @app.post("/api/jobs/manual")
    def add_manual_job():
        data = body()
        entry = {k: data.get(k, "") for k in ("url", "title", "company", "location", "work_mode",
                                             "experience", "posted", "description", "salary")}
        try:
            res = add_job(db(), config, entry)
        except ManualJobError as exc:
            raise ApiError(400, str(exc)) from exc
        return jsonify(job_id=res.job.job_id, created=res.created, status=res.job.status,
                       decision=res.decision, reasons=res.reasons), (201 if res.created else 200)

    @app.get("/api/jobs/<job_id>")
    def job(job_id: str):
        return jsonify(job_detail(job_or_404(job_id)))

    @app.post("/api/jobs/<job_id>/save")
    def save(job_id: str):
        """Bookmark a job. Separate from Shortlist: status, application and visits are untouched."""
        job = job_or_404(job_id)
        saved_at = save_job(db(), job.job_id, datetime.now(timezone.utc).isoformat(timespec="seconds"))
        return jsonify(job_id=job.job_id, saved=True, saved_at=saved_at)

    @app.delete("/api/jobs/<job_id>/save")
    def unsave(job_id: str):
        job = job_or_404(job_id)
        unsave_job(db(), job.job_id)
        return jsonify(job_id=job.job_id, saved=False, saved_at="")

    @app.post("/api/jobs/<job_id>/visit")
    def visit(job_id: str):
        """Record that the posting button was clicked. The URL comes from the stored job, never
        from the request, and must be http(s). Only job_visits changes: status and the
        application are untouched. Nothing is fetched; this does not mean the page loaded."""
        job = job_or_404(job_id)
        url = validate_url(job.official_job_url or "") or validate_url(job.application_url or "")
        if url is None:
            raise ApiError(400, "This job has no valid http(s) posting link, so no visit was recorded")
        saved = record_visit(db(), job.job_id, url, datetime.now(timezone.utc).isoformat(timespec="seconds"))
        return jsonify(job_id=job.job_id, visit=visit_fields(saved))

    @app.post("/api/jobs/<job_id>/status")
    def set_status(job_id: str):
        job_or_404(job_id)
        data = body()
        status = canonical_status(_text(data, "status", 40))
        if status is None:
            raise ApiError(400, "Unknown status")
        note = _text(data, "note")
        gated(lambda: transition_job(db(), job_id, status, note=note))
        return jsonify(job_detail(job_or_404(job_id)))

    @app.post("/api/jobs/<job_id>/prepare")
    def prepare(job_id: str):
        job_or_404(job_id)
        gated(lambda: build_pack(db(), job_id, config))
        return jsonify(job_detail(job_or_404(job_id)))

    @app.get("/api/jobs/<job_id>/prompt")
    def prompt(job_id: str):
        job_or_404(job_id)
        path = pack_dir_for(config, job_id) / "prompt.json"
        if not path.exists():
            raise ApiError(404, "No application pack yet; prepare it first")
        return jsonify(prompt=path.read_text(encoding="utf-8"))

    @app.put("/api/jobs/<job_id>/cover-note")
    def save_cover_note(job_id: str):
        job = job_or_404(job_id)
        if job.status != JobStatus.Preparing.value:
            raise ApiError(409, "The cover note can only be edited while the job is Preparing")
        text = _text(body(), "text", MAX_COVER_NOTE_CHARS)
        path = pack_dir_for(config, job_id) / "cover_note.md"
        if not path.parent.exists():
            raise ApiError(409, "Prepare the application pack first")
        path.write_text(text + "\n", encoding="utf-8")
        return jsonify(job_detail(job))

    @app.post("/api/jobs/<job_id>/approve")
    def approve(job_id: str):
        job_or_404(job_id)
        note = _text(body(), "note")
        gated(lambda: approve_pack(db(), job_id, note, config))
        return jsonify(job_detail(job_or_404(job_id)))

    @app.post("/api/jobs/<job_id>/record")
    def record(job_id: str):
        job_or_404(job_id)
        data = body()
        days = data.get("follow_up_days", 7)
        if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 90:
            raise ApiError(400, "follow_up_days must be a whole number from 1 to 90")
        status = gated(lambda: record_application(
            db(), job_id,
            channel=_text(data, "channel", 200),
            confirmation=_text(data, "confirmation", 500),
            cv_version=_text(data, "cv_version", 200),
            recipient=_text(data, "recipient", 200),
            notes=_text(data, "notes"),
            follow_up_days=days,
        ))
        return jsonify(recorded_status=status, **job_detail(job_or_404(job_id)))

    # ------------------------------------------------------------------ applications

    @app.get("/api/applications")
    def applications():
        conn = db()
        out: list[dict[str, Any]] = []
        for status in _PIPELINE:
            for row in search_jobs(conn, status=status.value):
                item = list_item(row)
                app_row = get_application(conn, item["job_id"])
                item["application"] = app_row.to_dict() if app_row else None
                item["cover_note_ready"] = cover_note_ready(config, item["job_id"])
                out.append(item)
        return jsonify(items=out)

    @app.post("/api/follow-ups/refresh")
    def refresh_follow_ups():
        return jsonify(marked=mark_due_follow_ups(db()))

    # ------------------------------------------------------------------ scoring

    @app.post("/api/eval/export")
    def eval_export():
        data = body()
        limit = data.get("limit", 50)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
            raise ApiError(400, "limit must be a whole number from 1 to 200")
        conn = db()
        if data.get("include_evaluated"):
            jobs_ = list_jobs(conn, status=JobStatus.New.value, limit=limit)
        else:
            jobs_ = list_stale_or_unevaluated_jobs(conn, status=JobStatus.New.value, limit=limit)
        if not jobs_:
            return jsonify(count=0, filename="", content="")
        path = export_eval_batch(jobs_, config, config.exports_dir)
        return jsonify(count=len(jobs_), filename=path.name,
                       content=path.read_text(encoding="utf-8"))

    @app.post("/api/eval/import")
    def eval_import():
        text = _text(body(), "text", MAX_IMPORT_CHARS)
        if not text:
            raise ApiError(400, "Paste Claude's JSON reply first")
        try:
            data = parse_eval_text(text)
        except json.JSONDecodeError as exc:
            raise ApiError(400, f"That is not valid JSON: {exc.msg} (line {exc.lineno})") from exc
        result = import_eval_results(db(), data, config)
        if result.messages:
            raise ApiError(422, f"Nothing imported: {result.errors} problem(s) found",
                           result.messages[:25])
        return jsonify(imported=result.imported, skipped=result.skipped,
                       hard_blocked=result.hard_blocked)

    # ------------------------------------------------------------------ companies

    @app.get("/api/companies")
    def companies():
        return jsonify(items=[c.to_dict() for c in list_companies(db(), limit=1000)])

    @app.post("/api/companies")
    def save_company():
        data = body()
        name = _text(data, "company", 200)
        if not name:
            raise ApiError(400, "Company name is required")
        fields = {k: _text(data, k, 2000) for k in (
            "website", "careers_url", "ats_type", "location", "product_industry",
            "public_contact", "contact_source", "research_notes")}
        for key in ("website", "careers_url"):
            if fields[key] and not validate_url(fields[key]):
                raise ApiError(400, f"'{key}' must be an http(s) URL")
        upsert_company(db(), Company(
            company=name, careers_checked_date=datetime.now(timezone.utc).date().isoformat(),
            **fields))
        return jsonify(get_company(db(), name).to_dict())

    # ------------------------------------------------------------------ sources & tasks

    @app.get("/api/sources")
    def sources():
        health = list_source_health(db())
        refreshed = list_source_refresh_status(db())
        items = [{
            "name": s.name, "display_name": s.display_name, "enabled": s.enabled,
            "access_method": s.access_method, "source_type": s.source_type,
            "docs_url": s.docs_url,
            **health.get(s.name, {"health": "unknown", "last_tested": ""}),
            **refreshed.get(s.name, {"last_attempt_at": "", "last_success_at": "", "last_error": ""}),
        } for s in config.sources.sources]
        base_city = config.profile.locations.get("base", "Lahore").split(",")[0].strip()
        roles = config.settings.filters.get("search_roles") or list(config.profile.positioning)
        roles = [r for r in roles if isinstance(r, str) and r.strip()][:9]
        manual = {
            "rozee": manual_search_urls(roles),
            # f_E=1,2 = Internship + Entry level experience filter.
            "linkedin": [f"https://www.linkedin.com/jobs/search/?keywords={quote(r)}"
                         f"&location={quote(base_city + ', Pakistan')}&f_E=1%2C2&sortBy=DD"
                         for r in roles],
            "indeed": [f"https://pk.indeed.com/jobs?q={quote(r)}&l={quote(base_city)}&fromage=7"
                       for r in roles],
        }
        boards = [{"name": p.get("name", ""), "careers_url": p.get("careers_url", ""),
                   "ats_type": p.get("ats_type", "")}
                  for p in config.sources.company_career_pages]
        return jsonify(items=items, manual_links=manual, company_boards=boards)

    def start_task(name: str, fn: Callable[[], dict[str, Any]]):
        if not tasks.start(name, fn):
            raise ApiError(409, f"'{tasks.running()}' is already running; wait for it to finish")
        return jsonify(tasks.snapshot()), 202

    @app.post("/api/refresh")
    @app.post("/api/discover")
    def refresh():
        """Manual refresh: same function, lock and rate limits as the scheduled task."""
        if refresh_status(config)["running"]:
            raise ApiError(409, "A refresh is already running (scheduled or manual); wait for it to finish")

        def run() -> dict[str, Any]:
            config.cache_dir.mkdir(parents=True, exist_ok=True)
            outcome = run_refresh(config, "manual")
            out = outcome.to_dict()
            if outcome.status == BUSY:
                return out
            if outcome.result is not None:
                out["new_jobs"] = [{"job_id": j.job_id, "title": j.title, "company": j.company,
                                    "location": j.location} for j in outcome.result.new_jobs[:25]]
            return out
        return start_task("refresh", run)

    @app.get("/api/refresh/status")
    def refresh_state():
        return jsonify(refresh_status(config))

    @app.get("/api/refresh/runs")
    def refresh_runs():
        limit = _int_arg("limit", 20, 1, 100)
        runs = []
        for r in list_refresh_runs(db(), limit=limit):
            duration = None
            if r.get("finished_at") and r.get("started_at"):
                try:
                    duration = round((datetime.fromisoformat(r["finished_at"])
                                      - datetime.fromisoformat(r["started_at"])).total_seconds())
                except ValueError:
                    duration = None
            runs.append({"id": r["id"], "trigger": r["trigger"], "status": r["status"],
                         "started_at": r["started_at"], "finished_at": r.get("finished_at") or "",
                         "duration_seconds": duration, "summary": _json_obj(r.get("summary")),
                         "error": (r.get("error") or "")[:500]})
        return jsonify(items=runs)

    _schedule_cache: dict[str, Any] = {}

    @app.get("/api/settings")
    def settings_view():
        """Read-only view of the search rules and schedule. Allowlisted fields only: no profile
        facts, file paths or secrets. Rules are changed in config/*.yaml, not from the browser."""
        filters = config.settings.filters
        now = datetime.now(timezone.utc)
        cached = _schedule_cache.get("value")
        if not cached or (now - _schedule_cache["at"]).total_seconds() > 60:
            raw = scheduler_status()
            cached = {k: raw.get(k, "") for k in
                      ("installed", "Status", "Next Run Time", "Last Run Time", "Last Result")}
            _schedule_cache.update(value=cached, at=now)
        refresh_cfg = config.settings.refresh if isinstance(config.settings.refresh, dict) else {}
        return jsonify(
            rules={
                "roles": list(CATEGORIES),
                "locations": list(LOCATION_CLASSES),
                "onsite_city": filters.get("onsite_city", ""),
                "allow_lahore_hybrid": bool(filters.get("allow_lahore_hybrid", False)),
                "experience_months_max": max_experience(),
                "strict_eligibility": bool(filters.get("strict_eligibility", False)),
                "search_roles": [r for r in filters.get("search_roles", []) if isinstance(r, str)][:20],
                "max_age_days": max(DATE_WINDOWS),
                "date_windows": list(DATE_WINDOWS),
            },
            refresh={k: refresh_cfg.get(k) for k in
                     ("interval_hours", "timezone", "max_age_days", "default_window_days", "lease_minutes")},
            schedule={"installed": cached.get("installed") == "yes", "status": cached.get("Status", ""),
                      "next_run": cached.get("Next Run Time", ""), "last_run": cached.get("Last Run Time", ""),
                      "last_result": cached.get("Last Result", "")},
            sources=[{"name": s.name, "display_name": s.display_name, "enabled": s.enabled,
                      "access_method": s.access_method} for s in config.sources.sources],
        )

    @app.post("/api/sources/test")
    def test_sources():
        def run() -> dict[str, Any]:
            config.cache_dir.mkdir(parents=True, exist_ok=True)
            results = asyncio.run(check_sources(config))
            now = datetime.now(timezone.utc).isoformat()
            conn = get_connection(config.db_path)
            try:
                for r in results:
                    record_source_health(conn, r.name, r.health, now)
            finally:
                conn.close()
            return {"results": [asdict(r) for r in results]}
        return start_task("sources_test", run)

    @app.get("/api/tasks")
    def task_states():
        return jsonify(tasks.snapshot())

    # ------------------------------------------------------------------ reports

    @app.get("/api/reports/<kind>")
    def report(kind: str):
        if kind not in ("daily", "weekly"):
            raise ApiError(404, "Unknown report")
        text = build_daily_report(db()) if kind == "daily" else build_weekly_report(db())
        return jsonify(kind=kind, markdown=text)

    @app.post("/api/reports/<kind>/save")
    def save_report(kind: str):
        if kind not in ("daily", "weekly"):
            raise ApiError(404, "Unknown report")
        text = build_daily_report(db()) if kind == "daily" else build_weekly_report(db())
        path = write_report(text, config.reports_dir, kind)
        return jsonify(path=str(path))

    # ------------------------------------------------------------------ SPA

    @app.get("/", defaults={"path": ""})
    @app.get("/<path:path>")
    def spa(path: str):
        if path.startswith("api/"):
            raise ApiError(404, "Unknown API endpoint")
        index = STATIC_DIR / "index.html"
        if not index.exists():
            return ("The UI has not been built yet. Run: cd frontend && npm install && "
                    "npm run build", 503, {"Content-Type": "text/plain; charset=utf-8"})
        candidate = (STATIC_DIR / path).resolve()
        if path and candidate.is_file() and STATIC_DIR.resolve() in candidate.parents:
            return static_file(path, candidate)
        # The page itself must always be revalidated, so a rebuilt app is picked up at once.
        resp = send_from_directory(STATIC_DIR, "index.html", max_age=0)
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    # Built assets have content hashes in their names (index-3f2a.js), so they never change:
    # cache them for a year and serve them gzip-compressed (about a third of the size).
    gzip_cache: dict[str, tuple[float, bytes]] = {}

    def static_file(path: str, file: Path):
        hashed = path.startswith("assets/")
        compressible = file.suffix in (".js", ".css", ".svg", ".json", ".html", ".txt", ".map")
        if compressible and "gzip" in request.headers.get("Accept-Encoding", ""):
            mtime = file.stat().st_mtime
            cached = gzip_cache.get(path)
            if not cached or cached[0] != mtime:
                cached = (mtime, gzip.compress(file.read_bytes(), compresslevel=6))
                gzip_cache[path] = cached
            mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
            if mime.startswith("text/") or mime in ("application/javascript", "application/json"):
                mime += "; charset=utf-8"
            resp = app.response_class(cached[1], mimetype=None, headers={"Content-Type": mime})
            resp.headers["Content-Encoding"] = "gzip"
            resp.headers["Vary"] = "Accept-Encoding"
        else:
            resp = send_from_directory(STATIC_DIR, path)
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable" if hashed else "no-cache"
        return resp

    return app

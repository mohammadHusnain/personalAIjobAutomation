"""CLI entry point: python -m jobsearch <command> (PRD §7.1)."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import ConfigError, load_config
from .db import (
    get_company, get_connection, list_companies, list_jobs, list_ranked_jobs,
    list_unevaluated_jobs, migrate, record_source_health, schema_version, table_exists,
    count_jobs, upsert_company,
)
from .application import (
    ApprovalError, approve_pack, build_pack, cover_note_ready, list_review_queue,
    mark_due_follow_ups, record_application,
)
from .discovery import check_sources, run_discovery
from .evaluation import export_eval_batch, import_eval_results, parse_eval_text
from .exporters import export_csv, export_xlsx
from .logging_setup import setup_logging
from .models import Company, JobStatus
from .reporting import build_daily_report, build_weekly_report, write_report
from .tracker import (
    GatedTransitionError, InvalidTransitionError, canonical_status, get_job_with_history,
    list_follow_ups, transition_job,
)

logger = logging.getLogger(__name__)

REQUIRED_TABLES = [
    "jobs", "job_sources", "evaluation", "applications",
    "companies", "sources", "status_log",
]


# ---------------------------------------------------------------------------
# Implemented commands
# ---------------------------------------------------------------------------

def cmd_init(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)

    for d in [cfg.db_path.parent, cfg.cache_dir, cfg.exports_dir, cfg.reports_dir,
              cfg.packs_dir, cfg.logs_dir]:
        d.mkdir(parents=True, exist_ok=True)

    conn = get_connection(cfg.db_path)
    migrate(conn)
    ver = schema_version(conn)

    source_count = _populate_sources(conn, cfg)
    conn.close()

    print(f"Initialized job search assistant")
    print(f"  DB:      {cfg.db_path}")
    print(f"  Schema:  v{ver}")
    print(f"  Sources: {source_count} registered")
    print(f"  Dirs:    data/cache, data/exports, data/reports, data/packs, data/logs")
    logger.info("init completed: schema v%d, %d sources", ver, source_count)
    return 0


def _populate_sources(conn, cfg) -> int:
    count = 0
    for s in cfg.sources.sources:
        conn.execute(
            "INSERT OR REPLACE INTO sources "
            "(source, source_type, docs_url, search_method, auth, free_quota, "
            "terms_attribution, last_tested, health, fallback) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                s.name, s.source_type, s.docs_url, s.access_method, "",
                s.free_quota, s.terms_attribution, "", "unknown",
                s.fallback or "",
            ),
        )
        count += 1
    conn.commit()
    return count


def cmd_doctor(args: argparse.Namespace) -> int:
    passed = 0
    failed = 0

    # Config check
    try:
        cfg = load_config(Path.cwd())
        print("[PASS] Config loaded")
        passed += 1
    except ConfigError as e:
        print(f"[FAIL] Config: {e}")
        failed += 1
        return 1

    setup_logging(cfg.logs_dir)

    # DB file check
    if cfg.db_path.exists():
        print(f"[PASS] DB exists: {cfg.db_path}")
        passed += 1
    else:
        print(f"[FAIL] DB not found: {cfg.db_path} (run 'init' first)")
        failed += 1
        _print_summary(passed, failed)
        return 1 if failed else 0

    conn = get_connection(cfg.db_path)

    # Schema version
    ver = schema_version(conn)
    if ver > 0:
        print(f"[PASS] Schema version: {ver}")
        passed += 1
    else:
        print(f"[FAIL] Schema not migrated (version {ver})")
        failed += 1

    # Tables
    for t in REQUIRED_TABLES:
        if table_exists(conn, t):
            passed += 1
        else:
            print(f"[FAIL] Missing table: {t}")
            failed += 1

    # Row counts
    jobs = count_jobs(conn)
    evals = conn.execute("SELECT COUNT(*) FROM evaluation").fetchone()[0]
    apps = conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
    sources = conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
    print(f"[INFO] Jobs: {jobs} | Evaluations: {evals} | Applications: {apps} | Sources: {sources}")

    # Data directories
    for name, path in [
        ("cache", cfg.cache_dir),
        ("exports", cfg.exports_dir),
        ("reports", cfg.reports_dir),
        ("packs", cfg.packs_dir),
        ("logs", cfg.logs_dir),
    ]:
        if path.exists():
            passed += 1
        else:
            print(f"[FAIL] Missing directory: {name} ({path})")
            failed += 1

    conn.close()
    _print_summary(passed, failed)
    return 1 if failed else 0


def _print_summary(passed: int, failed: int) -> None:
    total = passed + failed
    if failed == 0:
        print(f"\nAll {total} checks passed.")
    else:
        print(f"\n{passed}/{total} checks passed, {failed} failed.")


def cmd_profile_show(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    p = cfg.profile

    print("=== Candidate Profile ===\n")
    print(f"  Name:        {p.name or '(not set)'}")
    print(f"  Experience:  {p.experience_years} years")
    print(f"  Current:     {p.current_role or '(not set)'}")
    print()
    print("  Positioning:")
    for role in p.positioning:
        print(f"    - {role}")
    print()
    print("  Skills:")
    for category, skills in p.skills.items():
        print(f"    {category}: {', '.join(skills)}")
    print()
    if p.notable_projects:
        print("  Notable projects:")
        for proj in p.notable_projects:
            print(f"    - {proj.get('name', '?')}: {proj.get('description', '')}")
        print()
    loc = p.locations
    print(f"  Location:    {loc.get('base', '?')}")
    if loc.get("areas"):
        print(f"  Areas:       {', '.join(loc['areas'])}")
    if loc.get("modes"):
        print(f"  Work modes:  {', '.join(loc['modes'])}")
    if loc.get("remote_scope"):
        print(f"  Remote:      {loc['remote_scope']}")
    print()
    print(f"  Portfolio:   {p.links.get('portfolio') or '(not set)'}")
    print(f"  GitHub:      {p.links.get('github') or '(not set)'}")
    print(f"  LinkedIn:    {p.links.get('linkedin') or '(not set)'}")
    print(f"  CV path:     {p.cv_path or '(not set)'}")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)

    conn = get_connection(cfg.db_path)
    migrate(conn)

    status = getattr(args, "status", None)
    limit = getattr(args, "limit", 500)
    fmt = getattr(args, "format", "both")

    jobs = list_jobs(conn, status=status, limit=limit)
    conn.close()

    if not jobs:
        print("No jobs to export.")
        return 0

    cfg.exports_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []

    if fmt in ("csv", "both"):
        p = export_csv(jobs, cfg.exports_dir)
        paths.append(p)
        print(f"  CSV:  {p}")

    if fmt in ("xlsx", "both"):
        p = export_xlsx(jobs, cfg.exports_dir)
        paths.append(p)
        print(f"  XLSX: {p}")

    print(f"\nExported {len(jobs)} jobs.")
    logger.info("export completed: %d jobs, format=%s", len(jobs), fmt)
    return 0


def cmd_discover(args: argparse.Namespace) -> int:
    """discover = one refresh (same lock, rules and run record), or a no-write dry run."""
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)
    cfg.cache_dir.mkdir(parents=True, exist_ok=True)

    source_filter = getattr(args, "source", None)
    dry_run = getattr(args, "dry_run", False)
    trigger = getattr(args, "trigger", None) or "cli"

    if dry_run:
        conn = get_connection(cfg.db_path)
        migrate(conn)
        result = asyncio.run(run_discovery(cfg, conn, source_filter=source_filter, dry_run=True))
        conn.close()
        print("[DRY RUN] No changes written to DB.\n")
        status = "dry run"
    else:
        from .refresh import BUSY, FAILED, run_refresh
        outcome = run_refresh(cfg, trigger, source_filter=source_filter)
        if outcome.status == BUSY:
            print("Another refresh is already running (scheduled task or web app). Try again shortly.")
            return 0 if trigger == "scheduled" else 1
        if outcome.result is None:
            print(f"Refresh failed: {outcome.error}", file=sys.stderr)
            return 1
        result = outcome.result
        status = outcome.status
        if status == FAILED:
            print("Refresh FAILED: every source failed. Nothing was changed.\n")

    print(f"Discovery Results ({status})")
    print("=" * 40)
    for src, count in result.source_counts.items():
        print(f"  {src}: {count} listings")
    print(f"\n  Total fetched:    {result.total_fetched}")
    if result.filtered:
        parts = ", ".join(f"{kind} {n}" for kind, n in sorted(result.filtered.items()))
        print(f"  Filtered out:     {result.total_filtered} ({parts}) - not stored")
    print(f"  New jobs:         {result.total_new}"
          + (f"  ({result.total_unverified} need a check: Unverified)" if result.total_unverified else ""))
    print(f"  Already known:    {result.total_duplicate}"
          + (f"  ({result.total_updated} updated at source, {result.total_unchanged} unchanged)"
             if not dry_run else ""))
    if dry_run and result.filtered_details:
        print("\n  Filtered listings:")
        for line in result.filtered_details:
            print(f"    - {line}")
    if result.total_errors:
        print(f"  Errors:           {result.total_errors}")
        for err in result.errors:
            print(f"    - {err}")
    if result.warnings:
        print(f"  Warnings:         {len(result.warnings)}")
        for w in result.warnings[:15]:
            print(f"    - {w}")

    if result.new_jobs:
        print(f"\nNew jobs (showing up to 10):")
        for job in result.new_jobs[:10]:
            tag = " [Unverified]" if job.status == "Unverified" else ""
            print(f"  [{job.job_id}] {job.company} — {job.title} ({job.location}){tag}")

    logger.info(
        "discover completed: %d fetched, %d new, %d dups, %d errors",
        result.total_fetched, result.total_new, result.total_duplicate, result.total_errors,
    )
    return 1 if status == "failed" else 0


def cmd_schedule(args: argparse.Namespace) -> int:
    """Install, inspect or remove the Windows Task Scheduler task for the 2-hour refresh."""
    from . import scheduler_windows as sw
    from .refresh import interval_hours, next_run_after
    cfg = load_config(Path.cwd())
    action = getattr(args, "schedule_action", None) or "status"
    if sys.platform != "win32" and action != "status":
        print("Task Scheduler is Windows-only. On other systems run "
              "'python -m jobsearch refresh --trigger scheduled' from cron.", file=sys.stderr)
        return 1
    if action == "install":
        ok, msg = sw.install(cfg, cfg.root)
        print(msg)
        if not ok:
            print("Could not create the scheduled task (see message above).", file=sys.stderr)
            return 1
        print(f"\nScheduled '{sw.TASK_NAME}': every {interval_hours(cfg)} hours from 00:00 "
              f"{cfg.settings.timezone}, while you are logged in (the web app does not need to be open).")
        print(f"Next run: {next_run_after(cfg).astimezone(ZoneInfo(cfg.settings.timezone)):%Y-%m-%d %H:%M} "
              f"{cfg.settings.timezone}. Logs: {cfg.logs_dir}")
        return 0
    if action == "remove":
        ok, msg = sw.remove()
        print(msg)
        return 0 if ok else 1
    info = sw.status() if sys.platform == "win32" else {"installed": "n/a (not Windows)"}
    for key, value in info.items():
        print(f"  {key}: {value}")
    print(f"  Configured: every {interval_hours(cfg)}h from 00:00 {cfg.settings.timezone}")
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    """Add one job from a link (LinkedIn/Indeed/careers page). The link is never fetched."""
    from .manual import ManualJobError, add_job
    cfg = load_config(Path.cwd())
    conn = get_connection(cfg.db_path)
    migrate(conn)
    entry = {"url": args.url, "title": args.title, "company": args.company,
             "location": args.location or "", "work_mode": args.work_mode or "",
             "experience": args.experience or "", "posted": args.posted or "",
             "description": args.description or ""}
    try:
        res = add_job(conn, cfg, entry)
    except ManualJobError as exc:
        print(f"Not added: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()
    if not res.created:
        print(f"Already tracked: [{res.job.job_id}] {res.job.title} @ {res.job.company}")
        return 0
    print(f"Added [{res.job.job_id}] {res.job.title} @ {res.job.company} -> {res.job.status}")
    if res.reasons:
        print("  " + "; ".join(res.reasons))
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    """Import a JSON list of jobs (e.g. Indeed results Claude fetched via your connector)."""
    from .manual import import_jobs
    cfg = load_config(Path.cwd())
    path = Path(args.file)
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"Cannot read {path}: {exc}", file=sys.stderr)
        return 1
    if isinstance(entries, dict):
        entries = entries.get("jobs", [])
    if not isinstance(entries, list):
        print("Expected a JSON list of jobs (or {\"jobs\": [...]}).", file=sys.stderr)
        return 1
    conn = get_connection(cfg.db_path)
    migrate(conn)
    stats = import_jobs(conn, cfg, entries, source=args.source)
    conn.close()
    print(f"Imported: {stats['added']} added ({stats['eligible']} eligible, {stats['unverified']} "
          f"unverified, {stats['rejected']} ineligible), {stats['existing']} already tracked, "
          f"{stats['invalid']} invalid")
    for msg in stats["messages"][:20]:
        print(f"  - {msg}")
    return 0 if stats["invalid"] < len(entries) or not entries else 1


def cmd_recheck(args: argparse.Namespace) -> int:
    """Re-apply the strict eligibility rules to stored New/Unverified jobs."""
    from .discovery import recheck_jobs
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)
    conn = get_connection(cfg.db_path)
    migrate(conn)
    dry_run = getattr(args, "dry_run", False)
    result = recheck_jobs(cfg, conn, dry_run=dry_run)
    conn.close()

    if dry_run:
        print("[DRY RUN] No changes written to DB.\n")
    print("Eligibility re-check (New and Unverified jobs only; later stages untouched)")
    print("=" * 40)
    print(f"  Checked:          {result.checked}")
    print(f"  Unchanged:        {result.unchanged}")
    print(f"  -> New:           {result.to_new}")
    print(f"  -> Unverified:    {result.to_unverified}")
    print(f"  -> Ineligible:    {result.to_ineligible}")
    if result.changes and (dry_run or getattr(args, "verbose", False)):
        print("\nChanges:")
        for line in result.changes:
            print(f"  - {line}")
    logger.info("recheck: %d checked, %d new, %d unverified, %d ineligible",
                result.checked, result.to_new, result.to_unverified, result.to_ineligible)
    return 0


def cmd_eval_export(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)

    conn = get_connection(cfg.db_path)
    migrate(conn)

    status = getattr(args, "status", "New")
    limit = getattr(args, "limit", 20)

    if getattr(args, "include_evaluated", False):
        jobs = list_jobs(conn, status=status, limit=limit)
    else:
        jobs = list_unevaluated_jobs(conn, status=status, limit=limit)
    conn.close()

    if not jobs:
        print(f"No unevaluated jobs with status '{status}' to export for evaluation.")
        return 0

    path = export_eval_batch(jobs, cfg, cfg.exports_dir)
    print(f"Exported {len(jobs)} jobs for evaluation:")
    print(f"  File: {path}")
    print()
    print("Next steps:")
    print("  1. Open this JSON file")
    print("  2. Paste contents into a Claude chat with the scoring rubric")
    print("  3. Save Claude's JSON response to a file")
    print("  4. Run: python -m jobsearch eval import --file <response.json>")
    logger.info("eval export: %d jobs to %s", len(jobs), path)
    return 0


def cmd_eval_import(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)

    file_path = Path(getattr(args, "file", ""))
    if not file_path.exists():
        print(f"File not found: {file_path}", file=sys.stderr)
        return 1

    try:
        data = parse_eval_text(file_path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        print(f"Invalid JSON: {e}", file=sys.stderr)
        return 1

    conn = get_connection(cfg.db_path)
    migrate(conn)
    result = import_eval_results(conn, data, cfg)
    conn.close()

    if result.messages:
        print(f"Rejected: the file has {result.errors} problem(s); nothing was imported.",
              file=sys.stderr)
        for msg in result.messages[:10]:
            print(f"  - {msg}", file=sys.stderr)
        if len(result.messages) > 10:
            print(f"  ...and {len(result.messages) - 10} more", file=sys.stderr)
        return 1

    print("Evaluation Import Results")
    print("=" * 35)
    print(f"  Imported:     {result.imported}")
    print(f"  Skipped:      {result.skipped}")
    print(f"  Hard blocked: {result.hard_blocked}")
    if result.errors:
        print(f"  Errors:       {result.errors}")
    logger.info(
        "eval import: %d imported, %d skipped, %d blocked, %d errors",
        result.imported, result.skipped, result.hard_blocked, result.errors,
    )
    return 0


def cmd_rank(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)

    conn = get_connection(cfg.db_path)
    migrate(conn)

    band = getattr(args, "band", None)
    limit = getattr(args, "limit", 20)
    results = list_ranked_jobs(conn, fit_band=band, limit=limit,
                               include_inactive=getattr(args, "all", False))
    conn.close()

    if not results:
        print("No evaluated jobs found." + (f" (band filter: {band})" if band else ""))
        return 0

    print(f"{'#':>3}  {'Score':>5}  {'Band':<20}  {'Company':<20}  {'Title':<30}  {'Location'}")
    print("-" * 110)
    for i, (job, ev) in enumerate(results, 1):
        print(
            f"{i:>3}  {ev.total_score:>5.1f}  {ev.fit_band:<20}  "
            f"{job.company[:20]:<20}  {job.title[:30]:<30}  {job.location}"
        )
    print(f"\nShowing {len(results)} evaluated jobs.")
    return 0


def cmd_research_add(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)

    conn = get_connection(cfg.db_path)
    migrate(conn)

    company = Company(
        company=args.company,
        website=getattr(args, "website", "") or "",
        careers_url=getattr(args, "careers_url", "") or "",
        ats_type=getattr(args, "ats_type", "") or "",
        location=getattr(args, "location", "") or "",
        product_industry=getattr(args, "industry", "") or "",
        research_notes=getattr(args, "notes", "") or "",
    )
    upsert_company(conn, company)
    conn.close()

    print(f"Saved company: {args.company}")
    logger.info("research add: %s", args.company)
    return 0


def cmd_research_show(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)

    conn = get_connection(cfg.db_path)
    migrate(conn)
    c = get_company(conn, args.company)
    conn.close()

    if c is None:
        print(f"Company not found: {args.company}")
        return 1

    print(f"=== {c.company} ===")
    print(f"  Website:    {c.website or '(none)'}")
    print(f"  Careers:    {c.careers_url or '(none)'}")
    print(f"  ATS:        {c.ats_type or '(none)'}")
    print(f"  Location:   {c.location or '(none)'}")
    print(f"  Industry:   {c.product_industry or '(none)'}")
    print(f"  Checked:    {c.careers_checked_date or '(never)'}")
    print(f"  Contact:    {c.public_contact or '(none)'}")
    if c.research_notes:
        print(f"  Notes:      {c.research_notes}")
    return 0


def cmd_research_list(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)

    conn = get_connection(cfg.db_path)
    migrate(conn)
    limit = getattr(args, "limit", 50)
    companies = list_companies(conn, limit=limit)
    conn.close()

    if not companies:
        print("No companies recorded yet.")
        return 0

    print(f"{'Company':<25}  {'Industry':<15}  {'Location':<15}  {'ATS'}")
    print("-" * 70)
    for c in companies:
        print(
            f"{c.company[:25]:<25}  {c.product_industry[:15]:<15}  "
            f"{c.location[:15]:<15}  {c.ats_type}"
        )
    print(f"\n{len(companies)} companies.")
    return 0


def cmd_track_set(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)

    status = canonical_status(args.status)
    if status is None:
        print(f"Unknown status '{args.status}'. Valid: {', '.join(s.value for s in JobStatus)}",
              file=sys.stderr)
        return 1
    args.status = status

    conn = get_connection(cfg.db_path)
    migrate(conn)

    try:
        transition_job(conn, args.job, status, note=getattr(args, "note", "") or "")
    except GatedTransitionError as e:
        print(f"Blocked: {e}", file=sys.stderr)
        conn.close()
        return 1
    except InvalidTransitionError as e:
        print(f"Invalid transition: {e}", file=sys.stderr)
        conn.close()
        return 1
    except ValueError as e:
        print(str(e), file=sys.stderr)
        conn.close()
        return 1

    conn.close()
    print(f"Job {args.job} -> {args.status}")
    logger.info("track set: %s -> %s", args.job, args.status)
    return 0


def cmd_track_show(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)

    conn = get_connection(cfg.db_path)
    migrate(conn)
    result = get_job_with_history(conn, args.job)
    conn.close()

    if result is None:
        print(f"Job not found: {args.job}")
        return 1

    job, history = result
    print(f"=== {job.company} — {job.title} ===")
    print(f"  ID:       {job.job_id}")
    print(f"  Status:   {job.status}")
    print(f"  Location: {job.location}")
    if job.source_url:
        print(f"  URL:      {job.source_url}")

    if history:
        print(f"\n  Status History:")
        for entry in history:
            note_part = f"  ({entry.note})" if entry.note else ""
            print(f"    {entry.at[:19]}  {entry.from_status} -> {entry.to_status}{note_part}")
    else:
        print("\n  No status changes recorded.")
    return 0


def cmd_track_follow_ups(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)

    conn = get_connection(cfg.db_path)
    migrate(conn)
    limit = getattr(args, "limit", 20)
    newly_due = mark_due_follow_ups(conn)
    jobs = list_follow_ups(conn, limit=limit)
    conn.close()

    if newly_due:
        print(f"{len(newly_due)} job(s) reached their follow-up date and were marked Follow-up Due.\n")

    if not jobs:
        print("No jobs pending follow-up.")
        return 0

    print(f"{'#':>3}  {'Job ID':<14}  {'Company':<20}  {'Title':<30}  {'Location'}")
    print("-" * 95)
    for i, job in enumerate(jobs, 1):
        print(
            f"{i:>3}  {job.job_id:<14}  {job.company[:20]:<20}  "
            f"{job.title[:30]:<30}  {job.location}"
        )
    print(f"\n{len(jobs)} jobs pending follow-up.")
    return 0


def cmd_sources(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)
    conn = _open_db(cfg)

    if getattr(args, "sources_action", None) == "test":
        cfg.cache_dir.mkdir(parents=True, exist_ok=True)
        results = asyncio.run(check_sources(cfg, getattr(args, "source", None)))
        if not results:
            print("No enabled source matched.")
            conn.close()
            return 1
        now = datetime.now(timezone.utc).isoformat()
        for r in results:
            record_source_health(conn, r.name, r.health, now)
        conn.close()
        print(f"{'Source':<12}  {'Health':<15}  {'Jobs':>5}  Detail")
        print("-" * 90)
        for r in results:
            print(f"{r.name:<12}  {r.health:<15}  {r.listings:>5}  {r.detail}")
        return 1 if any(r.health == "failed" for r in results) else 0

    health = {
        row["source"]: (row["health"], row["last_tested"])
        for row in conn.execute("SELECT source, health, last_tested FROM sources").fetchall()
    }
    conn.close()
    print(f"{'Source':<12}  {'Enabled':<7}  {'Access':<12}  {'Health':<15}  Last tested")
    print("-" * 80)
    for s in cfg.sources.sources:
        h, tested = health.get(s.name, ("unknown", ""))
        print(f"{s.name:<12}  {'yes' if s.enabled else 'no':<7}  {s.access_method:<12}  "
              f"{h or 'unknown':<15}  {(tested or 'never')[:19]}")
    print("\nRun 'python -m jobsearch sources test' to check each source live.")
    return 0


def cmd_ui(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)

    for d in [cfg.db_path.parent, cfg.cache_dir, cfg.exports_dir, cfg.reports_dir,
              cfg.packs_dir, cfg.logs_dir]:
        d.mkdir(parents=True, exist_ok=True)
    conn = _open_db(cfg)
    if conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0] == 0:
        _populate_sources(conn, cfg)
    conn.close()

    try:
        from .web.app import STATIC_DIR, create_app
        from .web.launch import open_local_ui
    except ImportError as e:
        print(f"The web UI needs Flask: python -m pip install -r requirements.txt ({e})",
              file=sys.stderr)
        return 1

    if not (STATIC_DIR / "index.html").exists():
        print("Note: the frontend is not built yet. Run: cd frontend && npm install && npm run build")

    app = create_app(cfg)
    url = f"http://127.0.0.1:{args.port}"
    print(f"Job Search UI running at {url}")
    print("Keep this window open while you use it. Press Ctrl+C to stop.")
    if not args.no_browser:
        import threading
        threading.Timer(1.2, open_local_ui, args=(url,)).start()
    try:
        app.run(host="127.0.0.1", port=args.port, threaded=True, use_reloader=False)
    except OSError as e:
        print(f"Could not start on port {args.port}: {e}. Try: python -m jobsearch ui --port "
              f"{args.port + 1}", file=sys.stderr)
        return 1
    return 0


def _open_db(cfg):
    conn = get_connection(cfg.db_path)
    migrate(conn)
    return conn


def cmd_prepare(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)
    conn = _open_db(cfg)
    try:
        pack_dir = build_pack(conn, args.job, cfg)
    except (ApprovalError, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 1
    finally:
        conn.close()

    print(f"Application pack ready: {pack_dir}")
    print("  pack.md        job, evaluation, research, verified facts, checklist")
    print("  prompt.json    paste into a Claude chat to draft the cover note")
    print("  cover_note.md  replace the placeholder with your reviewed note")
    print(f"\nWhen ready: python -m jobsearch review approve --job {args.job} --note \"...\"")
    logger.info("prepare: pack built for %s", args.job)
    return 0


def cmd_review_list(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)
    conn = _open_db(cfg)
    jobs = list_review_queue(conn)
    conn.close()

    if not jobs:
        print("Review queue is empty.")
        return 0

    print(f"{'Job ID':<14}  {'Cover note':<11}  {'Company':<20}  {'Title'}")
    print("-" * 80)
    for job in jobs:
        ready = "ready" if cover_note_ready(cfg, job.job_id) else "placeholder"
        print(f"{job.job_id:<14}  {ready:<11}  {job.company[:20]:<20}  {job.title}")
    print(f"\n{len(jobs)} pack(s) awaiting approval.")
    return 0


def cmd_review_approve(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)
    conn = _open_db(cfg)
    try:
        approve_pack(conn, args.job, args.note, cfg)
    except (ApprovalError, ValueError) as e:
        print(f"Not approved: {e}", file=sys.stderr)
        return 1
    finally:
        conn.close()

    print(f"Approved {args.job}. Nothing has been sent.")
    print("Submit it yourself, then record it with:")
    print(f"  python -m jobsearch record --job {args.job} --channel \"...\" --confirmation \"...\"")
    logger.info("review approve: %s", args.job)
    return 0


def cmd_record(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)
    conn = _open_db(cfg)
    try:
        status = record_application(
            conn, args.job,
            channel=args.channel,
            confirmation=args.confirmation or "",
            cv_version=args.cv_version or "",
            recipient=args.recipient or "",
            notes=args.notes or "",
            follow_up_days=args.follow_up_days,
        )
    except (ApprovalError, ValueError) as e:
        print(f"Not recorded: {e}", file=sys.stderr)
        return 1
    finally:
        conn.close()

    if status == JobStatus.Applied.value:
        print(f"Recorded {args.job} as Applied (confirmation: {args.confirmation}).")
        print(f"Follow-up scheduled in {args.follow_up_days} days.")
    else:
        print(f"Recorded {args.job} as '{status}'. It is NOT marked Applied until you")
        print(f"add a confirmation: python -m jobsearch record --job {args.job} "
              f"--channel \"{args.channel}\" --confirmation \"...\"")
    logger.info("record: %s -> %s", args.job, status)
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    cfg = load_config(Path.cwd())
    setup_logging(cfg.logs_dir)
    conn = _open_db(cfg)
    kind = args.report_action
    text = build_daily_report(conn) if kind == "daily" else build_weekly_report(conn)
    conn.close()

    path = write_report(text, cfg.reports_dir, kind)
    print(text)
    print(f"Saved: {path}")
    logger.info("report %s written to %s", kind, path)
    return 0


# ---------------------------------------------------------------------------
# Stub for unimplemented commands
# ---------------------------------------------------------------------------

def cmd_stub(args: argparse.Namespace) -> int:
    print(f"Command '{args.command}' is not yet implemented.")
    return 0


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jobsearch",
        description="AI Job Search Discovery & Application Assistant",
    )
    sub = parser.add_subparsers(dest="command", help="Available commands")

    # Implemented
    sub.add_parser("init", help="Scaffold folders, create DB, register sources")
    sub.add_parser("doctor", help="Health check: config, DB, sources, dirs")

    profile_p = sub.add_parser("profile", help="View or edit the candidate profile")
    profile_sub = profile_p.add_subparsers(dest="profile_action")
    profile_sub.add_parser("show", help="Display the current profile")
    profile_sub.add_parser("edit", help="Edit the profile (not yet implemented)")

    # Implemented
    discover_p = sub.add_parser("discover", help="Fetch, normalize, dedup & persist new jobs")
    discover_p.add_argument("--source", default=None, help="Run only this source adapter")
    discover_p.add_argument("--dry-run", action="store_true", help="Fetch but don't write to DB")

    refresh_p = sub.add_parser(
        "refresh", help="Fetch, filter and update jobs once (what the 2-hour schedule runs)")
    refresh_p.add_argument("--trigger", choices=["scheduled", "manual", "cli"], default="cli",
                           help="Recorded with the run (the scheduled task passes 'scheduled')")
    refresh_p.add_argument("--source", default=None, help="Run only this source adapter")

    schedule_p = sub.add_parser("schedule", help="Windows Task Scheduler: automatic refresh every 2 hours")
    schedule_sub = schedule_p.add_subparsers(dest="schedule_action")
    schedule_sub.add_parser("install", help="Create/replace the scheduled task")
    schedule_sub.add_parser("status", help="Show the task's last and next run")
    schedule_sub.add_parser("remove", help="Delete the scheduled task")

    add_p = sub.add_parser("add", help="Add a job from a link (LinkedIn, Indeed, careers page); never fetched")
    add_p.add_argument("--url", required=True)
    add_p.add_argument("--title", required=True)
    add_p.add_argument("--company", required=True)
    add_p.add_argument("--location", default="")
    add_p.add_argument("--work-mode", dest="work_mode", default="", choices=["", "onsite", "hybrid", "remote"])
    add_p.add_argument("--experience", default="", help='e.g. "1-2 years"')
    add_p.add_argument("--posted", default="", help="Posting date, e.g. 2026-12-07")
    add_p.add_argument("--description", default="")

    import_p = sub.add_parser("import", help="Import a JSON list of jobs (e.g. Indeed results from Claude)")
    import_p.add_argument("--file", required=True)
    import_p.add_argument("--source", default=None, help="Source name for all entries (e.g. indeed)")

    recheck_p = sub.add_parser(
        "recheck", help="Re-apply role/location/experience rules to stored New & Unverified jobs")
    recheck_p.add_argument("--dry-run", action="store_true", help="Show changes without writing")
    recheck_p.add_argument("--verbose", action="store_true", help="List every status change")

    export_p = sub.add_parser("export", help="Export discovered jobs to CSV/XLSX")
    export_p.add_argument("--format", choices=["csv", "xlsx", "both"], default="both",
                          help="Output format (default: both)")
    export_p.add_argument("--status", default=None, help="Filter by job status")
    export_p.add_argument("--limit", type=int, default=500, help="Max jobs to export")

    eval_p = sub.add_parser("eval", help="Export/import evaluation batches")
    eval_sub = eval_p.add_subparsers(dest="eval_action")
    eval_export_p = eval_sub.add_parser("export", help="Export a batch for Claude scoring")
    eval_export_p.add_argument("--limit", type=int, default=20, help="Max jobs to export (default: 20)")
    eval_export_p.add_argument("--status", default="New", help="Filter by job status (default: New)")
    eval_export_p.add_argument("--include-evaluated", action="store_true",
                               help="Also re-export jobs that already have an evaluation")
    eval_import_p = eval_sub.add_parser("import", help="Import validated evaluation JSON")
    eval_import_p.add_argument("--file", required=True, help="Path to evaluation response JSON")

    rank_p = sub.add_parser("rank", help="Apply bands & blockers, list top opportunities")
    rank_p.add_argument("--band", default=None, help="Filter by fit band (e.g. 'High priority')")
    rank_p.add_argument("--limit", type=int, default=20, help="Max jobs to show (default: 20)")
    rank_p.add_argument("--all", action="store_true",
                        help="Include ineligible, duplicate, closed and withdrawn jobs")
    research_p = sub.add_parser("research", help="Record company research")
    research_sub = research_p.add_subparsers(dest="research_action")
    research_add_p = research_sub.add_parser("add", help="Add or update company research")
    research_add_p.add_argument("--company", required=True, help="Company name")
    research_add_p.add_argument("--website", default="", help="Company website URL")
    research_add_p.add_argument("--careers-url", default="", help="Careers page URL")
    research_add_p.add_argument("--ats-type", default="", help="ATS type (greenhouse, lever, etc.)")
    research_add_p.add_argument("--location", default="", help="Company location")
    research_add_p.add_argument("--industry", default="", help="Product/industry")
    research_add_p.add_argument("--notes", default="", help="Research notes")
    research_show_p = research_sub.add_parser("show", help="Show company details")
    research_show_p.add_argument("--company", required=True, help="Company name")
    research_list_p = research_sub.add_parser("list", help="List all researched companies")
    research_list_p.add_argument("--limit", type=int, default=50, help="Max companies to show")

    prepare_p = sub.add_parser("prepare", help="Build application pack for a job")
    prepare_p.add_argument("--job", required=True, help="Job ID (must be Shortlisted)")

    review_p = sub.add_parser("review", help="Show pending packs for approval")
    review_sub = review_p.add_subparsers(dest="review_action")
    review_sub.add_parser("list", help="List packs awaiting approval (default)")
    review_approve_p = review_sub.add_parser("approve", help="Approve a reviewed pack")
    review_approve_p.add_argument("--job", required=True, help="Job ID")
    review_approve_p.add_argument("--note", required=True, help="What you verified")

    record_p = sub.add_parser("record", help="Log an application you submitted yourself")
    record_p.add_argument("--job", required=True, help="Job ID (must be Approved)")
    record_p.add_argument("--channel", required=True, help="How you applied (portal, email, ...)")
    record_p.add_argument("--confirmation", default="",
                          help="Confirmation number/email subject; omit if none received")
    record_p.add_argument("--cv-version", default="", help="CV version used")
    record_p.add_argument("--recipient", default="", help="Recipient, if applicable")
    record_p.add_argument("--notes", default="", help="Notes")
    record_p.add_argument("--follow-up-days", type=int, default=7,
                          help="Days until follow-up (default: 7)")

    track_p = sub.add_parser("track", help="Update statuses, follow-ups, outcomes")
    track_sub = track_p.add_subparsers(dest="track_action")
    track_set_p = track_sub.add_parser("set", help="Transition a job's status")
    track_set_p.add_argument("--job", required=True, help="Job ID")
    track_set_p.add_argument("--status", required=True, help="New status")
    track_set_p.add_argument("--note", default="", help="Transition note")
    track_show_p = track_sub.add_parser("show", help="Show job status and history")
    track_show_p.add_argument("--job", required=True, help="Job ID")
    track_follow_ups_p = track_sub.add_parser("follow-ups", help="List jobs pending follow-up")
    track_follow_ups_p.add_argument("--limit", type=int, default=20, help="Max jobs to show")

    ui_p = sub.add_parser("ui", help="Open the web interface in your browser")
    ui_p.add_argument("--port", type=int, default=8765, help="Local port (default: 8765)")
    ui_p.add_argument("--no-browser", action="store_true", help="Don't open a browser tab")

    sources_p = sub.add_parser("sources", help="List sources or test their reachability")
    sources_sub = sources_p.add_subparsers(dest="sources_action")
    sources_test_p = sources_sub.add_parser("test", help="Fetch each enabled source once (no DB writes)")
    sources_test_p.add_argument("--source", default=None, help="Test only this source")

    report_p = sub.add_parser("report", help="Generate daily or weekly reports")
    report_sub = report_p.add_subparsers(dest="report_action")
    report_sub.add_parser("daily", help="Daily digest")
    report_sub.add_parser("weekly", help="Weekly summary")

    return parser


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------

COMMANDS = {
    "init": cmd_init,
    "doctor": cmd_doctor,
    "discover": cmd_discover,
    "refresh": cmd_discover,
    "schedule": cmd_schedule,
    "add": cmd_add,
    "import": cmd_import,
    "recheck": cmd_recheck,
    "export": cmd_export,
    "rank": cmd_rank,
    "prepare": cmd_prepare,
    "record": cmd_record,
    "sources": cmd_sources,
    "ui": cmd_ui,
}


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = build_parser()
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 0

    # Profile subcommand routing
    if args.command == "profile":
        if getattr(args, "profile_action", None) == "show":
            return cmd_profile_show(args)
        elif getattr(args, "profile_action", None) == "edit":
            args.command = "profile edit"
            return cmd_stub(args)
        else:
            print("Usage: python -m jobsearch profile {show|edit}")
            return 0

    # Eval subcommand routing
    if args.command == "eval":
        action = getattr(args, "eval_action", None)
        if action == "export":
            return cmd_eval_export(args)
        elif action == "import":
            return cmd_eval_import(args)
        else:
            print("Usage: python -m jobsearch eval {export|import}")
            return 0

    # Report subcommand routing
    if args.command == "report":
        if getattr(args, "report_action", None) in ("daily", "weekly"):
            return cmd_report(args)
        print("Usage: python -m jobsearch report {daily|weekly}")
        return 0

    # Review subcommand routing
    if args.command == "review":
        if getattr(args, "review_action", None) == "approve":
            return cmd_review_approve(args)
        return cmd_review_list(args)

    # Research subcommand routing
    if args.command == "research":
        action = getattr(args, "research_action", None)
        if action == "add":
            return cmd_research_add(args)
        elif action == "show":
            return cmd_research_show(args)
        elif action == "list":
            return cmd_research_list(args)
        else:
            print("Usage: python -m jobsearch research {add|show|list}")
            return 0

    # Track subcommand routing
    if args.command == "track":
        action = getattr(args, "track_action", None)
        if action == "set":
            return cmd_track_set(args)
        elif action == "show":
            return cmd_track_show(args)
        elif action == "follow-ups":
            return cmd_track_follow_ups(args)
        else:
            print("Usage: python -m jobsearch track {set|show|follow-ups}")
            return 0

    # Direct commands
    handler = COMMANDS.get(args.command, cmd_stub)
    return handler(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ConfigError as e:
        print(f"Config error: {e}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        logger.exception("Unhandled exception")
        sys.exit(1)

"""CLI entry point: python -m jobsearch <command> (PRD §7.1)."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .config import ConfigError, load_config
from .db import get_connection, migrate, schema_version, table_exists, count_jobs
from .logging_setup import setup_logging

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

    for d in [cfg.db_path.parent, cfg.cache_dir, cfg.exports_dir, cfg.reports_dir, cfg.logs_dir]:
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
    print(f"  Dirs:    data/cache, data/exports, data/reports, data/logs")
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

    # Stubs — will be implemented in later phases
    sub.add_parser("discover", help="Fetch, normalize, dedup & persist new jobs")

    eval_p = sub.add_parser("eval", help="Export/import evaluation batches")
    eval_sub = eval_p.add_subparsers(dest="eval_action")
    eval_sub.add_parser("export", help="Export a batch for Claude scoring")
    eval_sub.add_parser("import", help="Import validated evaluation JSON")

    sub.add_parser("rank", help="Apply bands & blockers, list top opportunities")
    sub.add_parser("research", help="Record company research")
    sub.add_parser("prepare", help="Build application pack for a job")
    sub.add_parser("review", help="Show pending packs for approval")
    sub.add_parser("record", help="Log an approved application")
    sub.add_parser("track", help="Update statuses, follow-ups, outcomes")
    sub.add_parser("sources", help="Test source reachability")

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
}


def main() -> int:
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
        if action:
            args.command = f"eval {action}"
        return cmd_stub(args)

    # Report subcommand routing
    if args.command == "report":
        action = getattr(args, "report_action", None)
        if action:
            args.command = f"report {action}"
        return cmd_stub(args)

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

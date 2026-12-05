"""QA scenario fixtures: realistic dataset, mock-source discovery, SIMULATED Claude replies.

Nothing here calls an AI service or the network. Claude's scoring step is manual in this
product (export -> paste into a Claude chat -> import), so tests substitute deterministic
simulated replies built from each job's expected category.
"""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from jobsearch.config import load_config
from jobsearch.db import get_connection, get_job_id_by_dedup_key, migrate
from jobsearch.discovery import run_discovery
from jobsearch.evaluation import _DIMENSIONS
from jobsearch.sources.base import RawListing, SourceUnavailableError
from jobsearch.sources.dedup import make_dedup_key

DATASET = json.loads(
    (Path(__file__).resolve().parent.parent / "fixtures" / "qa_jobs.json").read_text(encoding="utf-8")
)["jobs"]
BY_KEY = {e["key"]: e for e in DATASET}
SIMULATED_SCORE = {"strong": 90, "possible": 70, "unsuitable": 35, "blocked": 88}


def raw_from(entry: dict) -> RawListing:
    return RawListing(
        source_name=entry["source"], company_raw=entry["company"], title_raw=entry["title"],
        location_raw=entry["location"], url=entry["url"], posted_date_raw=entry["posted"],
        description_raw=entry["description"], work_mode_raw=entry["work_mode"],
        experience_raw=entry["experience"], salary_raw=entry["salary"],
    )


def mock_adapter(name: str, raws: list[RawListing] | None = None, error: Exception | None = None):
    adapter = MagicMock()
    adapter.name = name
    adapter.fetch = AsyncMock(side_effect=error) if error else AsyncMock(return_value=raws or [])
    adapter.take_warnings.return_value = []
    return adapter


def discover(cfg, conn, entries, failing: dict[str, Exception] | None = None, dry_run=False):
    by_source: dict[str, list[RawListing]] = defaultdict(list)
    for e in entries:
        by_source[e["source"]].append(raw_from(e))
    adapters = [mock_adapter(src, raws) for src, raws in by_source.items()]
    for src, exc in (failing or {}).items():
        adapters.append(mock_adapter(src, error=exc))
    with patch("jobsearch.discovery._ensure_registered"), \
         patch("jobsearch.discovery.get_enabled_adapters", return_value=adapters):
        return asyncio.run(run_discovery(cfg, conn, dry_run=dry_run))


def job_id_for(conn, key: str) -> str | None:
    e = BY_KEY[key]
    return get_job_id_by_dedup_key(conn, make_dedup_key(e["company"], e["title"], e["location"]))


def simulated_reply(conn, job_ids: list[str]) -> list[dict]:
    """SIMULATED Claude reply for the given exported job_ids (category-based scores)."""
    id_to_key = {job_id_for(conn, k): k for k in BY_KEY}
    reply = []
    for jid in job_ids:
        key = id_to_key.get(jid)
        category = BY_KEY[key]["expect"]["category"] if key else "possible"
        score = SIMULATED_SCORE[category]
        entry = {"job_id": jid, **{d: score for d in _DIMENSIONS}}
        entry.update({
            "hard_blockers": "unrelated domain" if category == "unsuitable" and key == "unrelated" else "",
            "missing_requirements": "",
            "rationale": f"SIMULATED {category}",
            "next_action": "Apply — good fit" if category == "strong" else "Review — needs closer look",
        })
        reply.append(entry)
    return reply


@pytest.fixture
def qa_cfg(tmp_project: Path):
    cfg = load_config(tmp_project)
    cfg.settings.rate_limit["min_interval_seconds"] = 0
    return cfg


@pytest.fixture
def qa_conn(qa_cfg):
    conn = get_connection(qa_cfg.db_path)
    migrate(conn)
    yield conn
    conn.close()

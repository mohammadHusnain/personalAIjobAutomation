"""LIVE integration tests — real HTTP GETs to public job sources. Opt-in only:

    JOBSEARCH_LIVE=1 python -m pytest tests/live -v

Read-only: nothing is submitted, sent or posted. The Claude scoring step is SIMULATED
(the product's AI step is a manual paste into a Claude chat; there is no AI API).
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from jobsearch.evaluation import _DIMENSIONS
from jobsearch.sources.greenhouse import GreenhouseAdapter
from jobsearch.sources.http_client import HttpClient, RateLimiter, ResponseCache
from jobsearch.sources.lever import LeverAdapter
from jobsearch.sources.mustakbil import MustakbilAdapter
from jobsearch.sources.normalize import validate_url
from jobsearch.sources.transform import raw_to_job
from jobsearch.sources.workable import WorkableAdapter
from jobsearch.sources.ashby import AshbyAdapter
from jobsearch.sources.recruitee import RecruiteeAdapter
from jobsearch.sources.remotive import RemotiveAdapter
from jobsearch.sources.smartrecruiters import SmartRecruitersAdapter

pytestmark = pytest.mark.skipif(
    os.environ.get("JOBSEARCH_LIVE") != "1", reason="live network tests; set JOBSEARCH_LIVE=1"
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def _http(tmp_path) -> HttpClient:
    cache = ResponseCache(tmp_path / "cache", {"listings": 12, "company_pages": 48})
    return HttpClient(cache, RateLimiter(min_interval=2.0, max_requests=40))


def _cfg(pages=None, base="Lahore, Pakistan"):
    cfg = MagicMock()
    cfg.sources.company_career_pages = pages or []
    cfg.profile.locations = {"base": base}
    return cfg


def _assert_normalized(listings, source):
    assert listings, f"{source}: no listings returned"
    jobs = [raw_to_job(r) for r in listings]
    for job in jobs:
        assert job.title and job.company, job
        assert job.official_job_url == "" or validate_url(job.official_job_url)
        assert job.dedup_key.count("|") == 2
    assert sum(1 for j in jobs if j.official_job_url.startswith("https://")) >= len(jobs) * 0.9
    return jobs


def test_LIVE_01_greenhouse_public_board(tmp_path):
    """Greenhouse API shape | real board 'gitlab' | listings normalize with https URLs"""
    adapter = GreenhouseAdapter(http_client=_http(tmp_path), config=_cfg(
        [{"name": "GitLab", "careers_url": "https://boards.greenhouse.io/gitlab"}]))
    _assert_normalized(asyncio.run(adapter.fetch()), "greenhouse")


def test_LIVE_02_lever_public_board(tmp_path):
    """Lever API shape | real board 'palantir' | listings normalize with https URLs"""
    adapter = LeverAdapter(http_client=_http(tmp_path), config=_cfg(
        [{"name": "Palantir", "careers_url": "https://jobs.lever.co/palantir"}]))
    _assert_normalized(asyncio.run(adapter.fetch()), "lever")


def test_LIVE_03_workable_devsinc(tmp_path):
    """Workable API | configured account devsinc-17 | Pakistani locations, descriptions present"""
    adapter = WorkableAdapter(http_client=_http(tmp_path), config=_cfg(
        [{"name": "Devsinc", "careers_url": "https://apply.workable.com/devsinc-17"}]))
    jobs = _assert_normalized(asyncio.run(adapter.fetch()), "workable")
    assert any(j.location in {"Lahore", "Islamabad", "Karachi", "Pakistan"} for j in jobs)
    assert any(j.description_summary for j in jobs)


def test_LIVE_04_mustakbil(tmp_path, monkeypatch):
    """Mustakbil listing + JSON-LD | Lahore computer-software, 3 detail pages | normalized, none expired"""
    import jobsearch.sources.mustakbil as m
    monkeypatch.setattr(m, "MAX_DETAIL_PAGES", 3)
    adapter = MustakbilAdapter(http_client=_http(tmp_path), config=_cfg())
    listings = asyncio.run(adapter.fetch())
    _assert_normalized(listings, "mustakbil")
    assert all(not m.is_expired(r.extra.get("valid_through", "")) for r in listings)


def test_LIVE_05_dead_board_reported_not_silent(tmp_path):
    """Dead configured board | greenhouse 'arbisoft' (404 on 2026-12-05) | SourceUnavailableError with 404"""
    from jobsearch.sources.base import SourceUnavailableError
    adapter = GreenhouseAdapter(http_client=_http(tmp_path), config=_cfg(
        [{"name": "Arbisoft", "careers_url": "https://boards.greenhouse.io/arbisoft"}]))
    with pytest.raises(SourceUnavailableError, match="404"):
        asyncio.run(adapter.fetch())


def _cli(*args, cwd):
    env = {**os.environ, "PYTHONPATH": str(PROJECT_ROOT)}
    return subprocess.run([sys.executable, "-m", "jobsearch", *args], capture_output=True,
                          text=True, errors="replace", cwd=str(cwd), env=env, timeout=600)


def test_LIVE_06_full_pipeline_real_discovery(tmp_project):
    """End-to-end on real data | init, discover (live), eval export, SIMULATED reply, import, rank, prepare, approve, record x2, report, sources test | every step succeeds; nothing sent"""
    assert _cli("init", cwd=tmp_project).returncode == 0

    r = _cli("discover", cwd=tmp_project)
    assert r.returncode == 0, r.stderr
    print(r.stdout)
    assert "New jobs:" in r.stdout
    new = int(r.stdout.split("New jobs:")[1].split()[0])
    assert new > 0, "live discovery found no jobs"

    r = _cli("eval", "export", "--limit", "50", cwd=tmp_project)
    assert r.returncode == 0, r.stderr
    export = Path(r.stdout.split("File:")[1].split()[0])
    payload = json.loads(export.read_text(encoding="utf-8"))
    # SIMULATED Claude reply: neutral 75s; the code's own blockers still apply on import.
    reply = [{"job_id": j["job_id"], **{d: 75 for d in _DIMENSIONS}, "hard_blockers": "",
              "missing_requirements": "", "rationale": "SIMULATED live-test reply",
              "next_action": "Review"} for j in payload["jobs"]]
    reply_file = tmp_project / "reply.json"
    reply_file.write_text("```json\n" + json.dumps(reply) + "\n```", encoding="utf-8")

    r = _cli("eval", "import", "--file", str(reply_file), cwd=tmp_project)
    assert r.returncode == 0, r.stderr
    print(r.stdout)

    r = _cli("rank", "--limit", "5", cwd=tmp_project)
    assert r.returncode == 0
    print(r.stdout)
    import sqlite3
    conn = sqlite3.connect(tmp_project / "data" / "jobsearch.db")
    row = conn.execute(
        "SELECT j.job_id FROM jobs j JOIN evaluation e ON j.job_id = e.job_id "
        "WHERE j.status = 'New' ORDER BY e.total_score DESC LIMIT 1").fetchone()
    blocked = conn.execute("SELECT COUNT(*) FROM jobs WHERE status = 'Ineligible'").fetchone()[0]
    conn.close()
    print(f"ineligible after import: {blocked}")
    assert row, "no eligible job to walk through the application flow"
    job = row[0]

    for step in (["track", "set", "--job", job, "--status", "shortlisted"],
                 ["prepare", "--job", job]):
        r = _cli(*step, cwd=tmp_project)
        assert r.returncode == 0, (step, r.stderr)

    r = _cli("review", "approve", "--job", job, "--note", "x", cwd=tmp_project)
    assert r.returncode == 1 and "placeholder" in r.stderr.lower()
    (tmp_project / "data" / "packs" / job / "cover_note.md").write_text("Reviewed.", encoding="utf-8")
    r = _cli("review", "approve", "--job", job, "--note", "Verified", cwd=tmp_project)
    assert r.returncode == 0 and "Nothing has been sent" in r.stdout

    r = _cli("record", "--job", job, "--channel", "portal", cwd=tmp_project)
    assert "NOT marked Applied" in r.stdout
    r = _cli("record", "--job", job, "--channel", "portal", "--confirmation", "LIVE-TEST",
             cwd=tmp_project)
    assert r.returncode == 0, r.stderr

    r = _cli("report", "daily", cwd=tmp_project)
    assert r.returncode == 0 and "| Applied | 1 |" in r.stdout

    r = _cli("sources", "test", cwd=tmp_project)
    print(r.stdout)
    assert "mustakbil" in r.stdout and "workable" in r.stdout


def test_LIVE_07_ashby_supabase(tmp_path):
    """Ashby API | configured board 'supabase' | real JSON parses into normalized jobs with https links"""
    adapter = AshbyAdapter(http_client=_http(tmp_path), config=_cfg(
        [{"name": "Supabase", "careers_url": "https://jobs.ashbyhq.com/supabase"}]))
    _assert_normalized(asyncio.run(adapter.fetch()), "ashby")


def test_LIVE_08_recruitee_hostaway(tmp_path):
    """Recruitee API | configured subdomain 'hostaway' | real JSON parses into normalized jobs"""
    adapter = RecruiteeAdapter(http_client=_http(tmp_path), config=_cfg(
        [{"name": "Hostaway", "careers_url": "https://hostaway.recruitee.com"}]))
    _assert_normalized(asyncio.run(adapter.fetch()), "recruitee")


def test_LIVE_09_remotive_single_request(tmp_path):
    """Remotive API (max ~4 calls/day!) | one category fetch | real JSON; jobs link back to remotive.com"""
    cfg = _cfg()
    cfg.profile.positioning = ["Full-Stack Engineer", "Frontend Engineer"]
    cfg.profile.skills = {"frontend": ["React", "Next.js"], "backend": ["Node.js", "Python"]}
    listings = asyncio.run(RemotiveAdapter(http_client=_http(tmp_path), config=cfg).fetch())
    if listings:
        jobs = _assert_normalized(listings, "remotive")
        assert all(j.official_job_url.startswith("https://remotive.com/") for j in jobs)


def test_LIVE_10_smartrecruiters_respects_robots(tmp_path):
    """SmartRecruiters | robots.txt disallows non-LinkedIn agents | adapter fails loudly, no API call made"""
    from jobsearch.sources.base import SourceUnavailableError
    adapter = SmartRecruitersAdapter(http_client=_http(tmp_path), config=_cfg(
        [{"name": "Devsinc", "careers_url": "https://careers.smartrecruiters.com/devsinc"}]))
    with pytest.raises(SourceUnavailableError, match="robots"):
        asyncio.run(adapter.fetch())

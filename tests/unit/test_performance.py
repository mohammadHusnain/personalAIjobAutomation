"""Performance changes must not change results.

- The two-step paged query (ids first, rows after) returns exactly what a plain reference
  implementation returns, for many filter / sort / page combinations, with stable paging.
- Overview breakdowns computed in SQL equal counting the listed rows.
- The covering index actually serves the count.
- The hard-blocker cache is hit on repeat and recomputed when a job's text changes.
- Built assets are served gzip-compressed with long caching; the page is always revalidated.
No network."""

from __future__ import annotations

import gzip
import itertools
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from jobsearch.config import load_config
from jobsearch.db import (
    EXPERIENCE_BUCKETS, HIDDEN_FROM_PRIMARY, get_connection, insert_job, listing_breakdown, migrate,
    record_visit, save_job, search_jobs_page, upsert_evaluation,
)
from jobsearch.models import Evaluation, Job
from jobsearch.web import app as web_app
from jobsearch.web.app import create_app

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
STATUSES = ["New", "New", "New", "Shortlisted", "Applied", "Unverified", "Ineligible", "Closed"]


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


@pytest.fixture(scope="module")
def dataset(tmp_path_factory):
    """~300 varied jobs with ties on purpose (same scores / dates), visits, saves, scores."""
    path = tmp_path_factory.mktemp("perf") / "perf.db"
    conn = get_connection(path)
    migrate(conn)
    rnd = random.Random(42)
    jobs: dict[str, dict] = {}
    for i in range(300):
        posted = NOW - timedelta(hours=rnd.choice([1, 5, 30, 24 * 6, 24 * 13, 24 * 20, 24 * 29, 24 * 45]))
        months = rnd.choice([None, 6, 12, 18, 24, 36])
        job = Job(
            job_id=f"p{i:03d}", dedup_key=f"k|{i}", company=rnd.choice(["Acme", "beta Labs", "Zeta", "acme"]),
            title=rnd.choice(["React Developer", "Backend Engineer", "Full Stack Dev", "Product Engineer"]),
            location="Lahore", status=rnd.choice(STATUSES), discovered_at=iso(posted + timedelta(hours=rnd.choice([0, 1, 2]))),
            posted_at=rnd.choice([iso(posted)] * 9 + [""]), posted_precision="datetime",
            role_family=rnd.choice(["frontend", "backend", "fullstack", "product", ""]),
            country_eligibility=rnd.choice(["lahore_onsite", "lahore_hybrid", "remote_pk"]),
            source=rnd.choice(["greenhouse", "lever", "ashby"]), official_job_url=f"https://x.example/{i}",
            description_summary="Build things. " * 40, experience_months=months,
            pre_score=rnd.choice([50.0, 60.0, 60.0, 75.0, None]), key_skills=rnd.choice(["React", "Python", ""]),
        )
        insert_job(conn, job)
        row = {**job.to_dict(), "total_score": None, "fit_band": None, "last_visited_at": None, "saved_at": ""}
        if rnd.random() < 0.3:
            score = rnd.choice([55.0, 70.0, 70.0, 85.0])
            band = "High priority" if score >= 80 else "Worth reviewing"
            upsert_evaluation(conn, Evaluation(job_id=job.job_id, total_score=score, fit_band=band, evaluated_at=iso(NOW)))
            row.update(total_score=score, fit_band=band)
        if rnd.random() < 0.25:
            at = iso(NOW - timedelta(minutes=rnd.choice([5, 10, 10, 60])))
            record_visit(conn, job.job_id, job.official_job_url, at)
            row["last_visited_at"] = at
        if rnd.random() < 0.2:
            at = iso(NOW - timedelta(minutes=rnd.choice([3, 7, 7])))
            save_job(conn, job.job_id, at)
            row["saved_at"] = at
        jobs[job.job_id] = row
    yield conn, jobs
    conn.close()


def reference(jobs: dict[str, dict], *, sort="score", status=None, band=None, source=None, query=None,
              include_inactive=True, location_class=None, posted_since=None, role_family=None,
              experience=None, visited=None, saved=None, max_experience_months=None, exclude_statuses=()):
    """Plain-Python statement of what each filter and sort means."""
    out = []
    for j in jobs.values():
        m = j["experience_months"]
        if j["status"] in exclude_statuses: continue
        if max_experience_months is not None and m is not None and m > max_experience_months: continue
        if role_family and j["role_family"] != role_family: continue
        if experience in EXPERIENCE_BUCKETS:
            low, high = EXPERIENCE_BUCKETS[experience]
            if m is not None and not ((m > low if low else m >= low) and m <= high): continue
        if visited == "yes" and not j["last_visited_at"]: continue
        if visited == "no" and j["last_visited_at"]: continue
        if saved == "yes" and not j["saved_at"]: continue
        if saved == "no" and j["saved_at"]: continue
        if status and j["status"] != status: continue
        if location_class and j["country_eligibility"] != location_class: continue
        if posted_since and (not j["posted_at"] or j["posted_at"] < posted_since): continue
        if band == "unscored" and j["total_score"] is not None: continue
        if band == "scored" and j["total_score"] is None: continue
        if band and band not in ("scored", "unscored") and j["fit_band"] != band: continue
        if source and j["source"] != source: continue
        if query and not any(query.lower() in (j[f] or "").lower() for f in ("title", "company", "location", "key_skills")): continue
        if not include_inactive and not status and j["status"] in HIDDEN_FROM_PRIMARY: continue
        out.append(j)

    def ordered(rows, keys):
        # stable multi-key sort: apply the least significant key first
        for key, desc in reversed(keys):
            rows = sorted(rows, key=key, reverse=desc)
        return rows

    jid = (lambda r: r["job_id"], False)
    keys = {
        "score": [(lambda r: r["total_score"] is None, False),
                  (lambda r: r["total_score"] if r["total_score"] is not None else (r["pre_score"] or 0), True),
                  (lambda r: r["posted_at"], True), jid],
        "posted": [(lambda r: r["posted_at"], True), (lambda r: r["discovered_at"], True), jid],
        "discovered": [(lambda r: r["discovered_at"], True), jid],
        "company": [(lambda r: r["company"].lower(), False), (lambda r: r["posted_at"], True), jid],
        "visited": [(lambda r: r["last_visited_at"] is None, False), (lambda r: r["last_visited_at"] or "", True),
                    (lambda r: r["posted_at"], True), jid],
        "saved": [(lambda r: not r["saved_at"], False), (lambda r: r["saved_at"], True),
                  (lambda r: r["posted_at"], True), jid],
    }[sort]
    return [r["job_id"] for r in ordered(out, keys)]


SINCE30 = iso(NOW - timedelta(days=30))
FILTER_SETS = [
    {},
    {"include_inactive": False, "posted_since": SINCE30, "max_experience_months": 24, "exclude_statuses": ("Ineligible",)},
    {"posted_since": iso(NOW - timedelta(days=7)), "role_family": "frontend"},
    {"experience": "0-1", "max_experience_months": 24},
    {"experience": "1-2", "location_class": "remote_pk", "include_inactive": False},
    {"visited": "no", "saved": "yes"},
    {"visited": "yes", "source": "lever", "posted_since": SINCE30},
    {"band": "scored"}, {"band": "unscored", "status": "New"}, {"band": "High priority"},
    {"query": "acme"}, {"query": "react", "include_inactive": False},
    {"status": "Unverified"},
]


@pytest.mark.parametrize("filters", FILTER_SETS)
@pytest.mark.parametrize("sort", ["score", "posted", "discovered", "company", "visited", "saved"])
def test_paged_query_matches_reference_and_pages_are_stable(dataset, filters, sort):
    conn, jobs = dataset
    expected = reference(jobs, sort=sort, **filters)
    got_all, totals = search_jobs_page(conn, sort=sort, limit=1000, **filters)
    assert [r["job_id"] for r in got_all] == expected
    assert totals["total"] == len(expected)
    assert totals["visited"] == sum(1 for i in expected if jobs[i]["last_visited_at"])
    assert totals["saved"] == sum(1 for i in expected if jobs[i]["saved_at"])
    # Walking the pages gives every job exactly once, in the same order.
    walked = []
    for page in itertools.count():
        rows, _ = search_jobs_page(conn, sort=sort, limit=7, offset=page * 7, **filters)
        if not rows:
            break
        walked += [r["job_id"] for r in rows]
    assert walked == expected


def test_rows_carry_visit_save_and_score_fields(dataset):
    conn, jobs = dataset
    rows, _ = search_jobs_page(conn, limit=1000)
    for r in rows:
        j = jobs[r["job_id"]]
        assert r["total_score"] == j["total_score"]
        assert (r["visit_count"] > 0) == bool(j["last_visited_at"])
        assert r["saved_at"] == j["saved_at"]
        assert r["description_summary"]                 # full row for the page's jobs


def test_count_only_call_returns_no_rows(dataset):
    conn, jobs = dataset
    rows, totals = search_jobs_page(conn, limit=0)
    assert rows == [] and totals["total"] == len(jobs)


@pytest.mark.parametrize("filters", FILTER_SETS[:6])
def test_breakdown_equals_counting_the_listed_rows(dataset, filters):
    conn, jobs = dataset
    ids = reference(jobs, **filters)
    expected = {"role": {}, "source": {}, "location": {}, "experience": {}}
    for i in ids:
        j = jobs[i]
        m = j["experience_months"]
        for key, val in (("role", j["role_family"] or "unclassified"), ("source", j["source"] or "unknown"),
                         ("location", j["country_eligibility"] or "unclassified"),
                         ("experience", "Not stated" if m is None else "0–1 years" if m <= 12 else "1–2 years")):
            expected[key][val] = expected[key].get(val, 0) + 1
    assert listing_breakdown(conn, **filters) == expected


def test_count_uses_the_covering_index(dataset):
    conn, _ = dataset
    plan = " ".join(r[-1] for r in conn.execute(
        "EXPLAIN QUERY PLAN SELECT COUNT(*) FROM jobs j "
        "LEFT JOIN job_visits v ON j.job_id = v.job_id LEFT JOIN job_saves sv ON j.job_id = sv.job_id "
        "WHERE j.status NOT IN ('Ineligible') AND j.experience_months <= 24 AND j.posted_at != '' "
        "AND j.posted_at >= ?", (SINCE30,)))
    assert "COVERING INDEX idx_jobs_listing" in plan


# ----------------------------------------------------------------------------- web layer

@pytest.fixture
def cfg(tmp_project: Path):
    return load_config(tmp_project)


@pytest.fixture
def client(cfg):
    app = create_app(cfg)
    app.config["TESTING"] = True
    return app.test_client()


def _seed(cfg, **kw):
    conn = get_connection(cfg.db_path)
    migrate(conn)
    base = dict(job_id="j1", dedup_key="k|1", company="Acme", title="Junior React Developer", location="Lahore",
                status="New", discovered_at=iso(datetime.now(timezone.utc)), role_family="frontend",
                country_eligibility="lahore_onsite", posted_at=iso(datetime.now(timezone.utc) - timedelta(hours=2)),
                posted_precision="datetime", official_job_url="https://x.example/1",
                description_summary="Build React features with TypeScript.")
    base.update(kw)
    insert_job(conn, Job(**base))
    conn.close()


def test_blocker_check_is_cached_and_recomputed_when_the_job_changes(client, cfg):
    _seed(cfg)
    real = web_app.check_hard_blockers
    with patch("jobsearch.web.app.check_hard_blockers", side_effect=real) as spy:
        first = client.get("/api/jobs?posted_within=1").get_json()["items"][0]["blockers"]
        client.get("/api/jobs?posted_within=1")
        assert spy.call_count == 1 and first == []
        conn = get_connection(cfg.db_path)
        conn.execute("UPDATE jobs SET description_summary = ? WHERE job_id = 'j1'",
                     ("Candidates must be located in the US. Build React features.",))
        conn.commit()
        conn.close()
        changed = client.get("/api/jobs?posted_within=1").get_json()["items"][0]["blockers"]
        assert spy.call_count == 2
        assert any("location" in b for b in changed)


@pytest.fixture
def built_static(tmp_path, monkeypatch):
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<!doctype html><div id=root></div>", encoding="utf-8")
    (static / "assets" / "index-abc123.js").write_text("console.log('x');" * 200, encoding="utf-8")
    (tmp_path / "secret.txt").write_text("nope", encoding="utf-8")
    monkeypatch.setattr(web_app, "STATIC_DIR", static)
    return static


def test_assets_are_gzipped_and_cached_long(client, built_static):
    r = client.get("/assets/index-abc123.js", headers={"Accept-Encoding": "gzip, br"})
    assert r.status_code == 200
    assert r.headers["Content-Encoding"] == "gzip" and "Accept-Encoding" in r.headers["Vary"]
    assert "immutable" in r.headers["Cache-Control"]
    assert gzip.decompress(r.data) == (built_static / "assets" / "index-abc123.js").read_bytes()
    assert "javascript" in r.headers["Content-Type"]


def test_assets_plain_when_gzip_not_accepted(client, built_static):
    r = client.get("/assets/index-abc123.js", headers={"Accept-Encoding": "identity"})
    assert "Content-Encoding" not in r.headers
    assert r.data == (built_static / "assets" / "index-abc123.js").read_bytes()


def test_page_is_always_revalidated(client, built_static):
    for path in ("/", "/jobs", "/jobs/abc"):
        r = client.get(path)
        assert r.status_code == 200 and r.headers["Cache-Control"] == "no-cache"
        assert b"id=root" in r.data


def test_files_outside_static_are_never_served(client, built_static):
    r = client.get("/../secret.txt")
    assert b"nope" not in r.data
    r = client.get("/assets/%2e%2e/%2e%2e/secret.txt")
    assert b"nope" not in r.data


def test_text_search_uses_the_covering_index(dataset):
    """Search must filter status / experience in idx_jobs_listing before reading rows."""
    from jobsearch.db import _LISTING_JOINS, _listing_where
    conn, _ = dataset
    where, params = _listing_where(include_inactive=False, posted_since=SINCE30, max_experience_months=24,
                                   exclude_statuses=("Ineligible",), query="react")
    plan = " ".join(r[-1] for r in conn.execute(f"EXPLAIN QUERY PLAN SELECT COUNT(*) FROM jobs j{_LISTING_JOINS}{where}", params))
    assert "idx_jobs_listing" in plan and "idx_jobs_posted_at" not in plan

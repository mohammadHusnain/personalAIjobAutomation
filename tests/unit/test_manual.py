"""Add-by-link and import: LinkedIn/Indeed links are stored, never fetched; same rules apply."""

from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import patch

import pytest

from jobsearch.config import load_config
from jobsearch.db import count_jobs, get_connection, get_job, migrate
from jobsearch.manual import ManualJobError, add_job, import_jobs, parse_job_link

TODAY = date.today().isoformat()


@pytest.fixture
def ctx(tmp_project):
    cfg = load_config(tmp_project)
    conn = get_connection(cfg.db_path)
    migrate(conn)
    yield cfg, conn
    conn.close()


def entry(**kw):
    base = {"url": "https://www.linkedin.com/jobs/view/react-developer-at-acme-3999888777/",
            "title": "Junior React Developer", "company": "Acme", "location": "Lahore, Pakistan",
            "work_mode": "onsite", "experience": "0-1 years", "posted": TODAY,
            "description": "Build React and Next.js features."}
    base.update(kw)
    return base


class TestParseLink:
    @pytest.mark.parametrize("url,expected", [
        ("https://www.linkedin.com/jobs/view/4012345678/", ("linkedin", "4012345678")),
        ("https://www.linkedin.com/jobs/view/react-dev-at-acme-4012345678", ("linkedin", "4012345678")),
        ("https://www.linkedin.com/jobs/search/?currentJobId=4012345678", ("linkedin", "4012345678")),
        ("https://pk.indeed.com/viewjob?jk=1a2b3c4d5e6f7a8b", ("indeed", "1a2b3c4d5e6f7a8b")),
        ("https://pk.indeed.com/jobs?q=react&vjk=abcdef1234567890", ("indeed", "abcdef1234567890")),
        ("https://careers.example.com/jobs/1", ("manual", "")),
    ])
    def test_ids(self, url, expected):
        assert parse_job_link(url) == expected


class TestAdd:
    def test_eligible_linkedin_job_added_without_fetching(self, ctx):
        cfg, conn = ctx
        with patch("httpx.AsyncClient") as client, patch("httpx.get") as get:
            res = add_job(conn, cfg, entry())
        client.assert_not_called(); get.assert_not_called()
        assert res.created and res.decision == "eligible"
        job = get_job(conn, res.job.job_id)
        assert (job.source, job.source_job_id, job.status) == ("linkedin", "3999888777", "New")
        assert job.posted_precision == "date" and job.country_eligibility == "lahore_onsite"

    def test_same_link_twice_not_duplicated(self, ctx):
        cfg, conn = ctx
        add_job(conn, cfg, entry())
        again = add_job(conn, cfg, entry(title="Junior React Developer (edited)"))
        assert not again.created and count_jobs(conn) == 1

    def test_rejected_job_stored_as_ineligible_with_reason(self, ctx):
        cfg, conn = ctx
        res = add_job(conn, cfg, entry(url="https://pk.indeed.com/viewjob?jk=1a2b3c4d5e6f7a8b",
                                       title="Senior Software Engineer", experience="5+ years"))
        assert res.created and get_job(conn, res.job.job_id).status == "Ineligible"
        assert res.reasons and get_job(conn, res.job.job_id).source == "indeed"

    def test_missing_posting_date_is_unverified(self, ctx):
        cfg, conn = ctx
        res = add_job(conn, cfg, entry(posted=""))
        assert get_job(conn, res.job.job_id).status == "Unverified"

    @pytest.mark.parametrize("bad", [
        {"url": "javascript:alert(1)"}, {"url": ""}, {"title": ""}, {"company": ""},
        {"work_mode": "sometimes"}, {"title": "x" * 300}, {"description": ["not", "text"]},
    ])
    def test_invalid_input_rejected(self, ctx, bad):
        cfg, conn = ctx
        with pytest.raises(ManualJobError):
            add_job(conn, cfg, entry(**bad))
        assert count_jobs(conn) == 0


class TestImport:
    def test_batch_stats(self, ctx):
        cfg, conn = ctx
        jobs = [entry(url="https://pk.indeed.com/viewjob?jk=aaaaaaaaaaaaaaa1"),
                entry(url="https://pk.indeed.com/viewjob?jk=aaaaaaaaaaaaaaa1"),          # duplicate
                entry(url="https://pk.indeed.com/viewjob?jk=aaaaaaaaaaaaaaa2", title="Account Executive"),
                entry(url="https://pk.indeed.com/viewjob?jk=aaaaaaaaaaaaaaa3", title=""),  # invalid
                "not a dict"]
        stats = import_jobs(conn, cfg, jobs, source="indeed")
        assert (stats["added"], stats["existing"], stats["eligible"], stats["rejected"], stats["invalid"]) == \
            (2, 1, 1, 1, 2)

    def test_api_endpoint(self, tmp_project):
        from jobsearch.web.app import create_app
        cfg = load_config(tmp_project)
        client = create_app(cfg).test_client()
        r = client.post("/api/jobs/manual", json=entry(), headers={"X-Jobsearch": "1"})
        assert r.status_code == 201 and r.get_json()["decision"] == "eligible"
        assert client.post("/api/jobs/manual", json=entry(), headers={"X-Jobsearch": "1"}).status_code == 200
        bad = client.post("/api/jobs/manual", json=entry(url="ftp://x"), headers={"X-Jobsearch": "1"})
        assert bad.status_code == 400

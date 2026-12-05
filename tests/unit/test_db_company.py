"""Tests for company DB helpers: upsert, get, list."""

from __future__ import annotations

import pytest

from jobsearch.db import get_company, list_companies, upsert_company
from jobsearch.models import Company


def _make_company(name: str = "Acme Corp", **kw) -> Company:
    defaults = {
        "company": name,
        "website": "https://acme.com",
        "careers_url": "https://acme.com/careers",
        "ats_type": "greenhouse",
        "location": "Lahore",
        "product_industry": "SaaS",
        "careers_checked_date": "2026-12-01",
        "public_contact": "",
        "contact_source": "",
        "research_notes": "Good tech company",
    }
    defaults.update(kw)
    return Company(**defaults)


class TestUpsertGetCompany:
    def test_upsert_and_get_roundtrip(self, tmp_db):
        upsert_company(tmp_db, _make_company())
        got = get_company(tmp_db, "Acme Corp")
        assert got is not None
        assert got.company == "Acme Corp"
        assert got.website == "https://acme.com"

    def test_get_nonexistent_returns_none(self, tmp_db):
        assert get_company(tmp_db, "Nope Inc") is None

    def test_overwrite_on_re_upsert(self, tmp_db):
        upsert_company(tmp_db, _make_company(website="https://old.com"))
        upsert_company(tmp_db, _make_company(website="https://new.com"))
        got = get_company(tmp_db, "Acme Corp")
        assert got.website == "https://new.com"

    def test_all_fields_persisted(self, tmp_db):
        c = _make_company(
            ats_type="lever",
            product_industry="Fintech",
            public_contact="hr@acme.com",
            contact_source="website",
            research_notes="Series B, 200 employees",
        )
        upsert_company(tmp_db, c)
        got = get_company(tmp_db, "Acme Corp")
        assert got.ats_type == "lever"
        assert got.product_industry == "Fintech"
        assert got.public_contact == "hr@acme.com"
        assert got.contact_source == "website"
        assert got.research_notes == "Series B, 200 employees"

    def test_multiple_companies(self, tmp_db):
        upsert_company(tmp_db, _make_company("Alpha"))
        upsert_company(tmp_db, _make_company("Beta"))
        upsert_company(tmp_db, _make_company("Gamma"))
        assert get_company(tmp_db, "Alpha") is not None
        assert get_company(tmp_db, "Beta") is not None
        assert get_company(tmp_db, "Gamma") is not None


class TestListCompanies:
    def test_empty(self, tmp_db):
        assert list_companies(tmp_db) == []

    def test_ordered_by_name(self, tmp_db):
        upsert_company(tmp_db, _make_company("Zebra"))
        upsert_company(tmp_db, _make_company("Alpha"))
        upsert_company(tmp_db, _make_company("Middle"))
        companies = list_companies(tmp_db)
        names = [c.company for c in companies]
        assert names == ["Alpha", "Middle", "Zebra"]

    def test_limit(self, tmp_db):
        for i in range(5):
            upsert_company(tmp_db, _make_company(f"Company_{i}"))
        assert len(list_companies(tmp_db, limit=3)) == 3

    def test_returns_company_objects(self, tmp_db):
        upsert_company(tmp_db, _make_company())
        companies = list_companies(tmp_db)
        assert len(companies) == 1
        assert isinstance(companies[0], Company)
        assert companies[0].company == "Acme Corp"

    def test_unicode_company_name(self, tmp_db):
        upsert_company(tmp_db, _make_company("ٹیسٹ کمپنی"))
        got = get_company(tmp_db, "ٹیسٹ کمپنی")
        assert got is not None
        assert got.company == "ٹیسٹ کمپنی"

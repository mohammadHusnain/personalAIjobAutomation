"""Tests for field normalization functions."""

from __future__ import annotations

from datetime import date

import pytest

from jobsearch.sources.normalize import (
    display_company,
    display_title,
    normalize_company,
    normalize_date,
    normalize_location,
    normalize_title,
    sanitize_description,
    validate_url,
)


class TestNormalizeCompany:
    def test_strips_pvt_ltd(self):
        assert normalize_company("Systems Pvt. Ltd.") == "Systems"

    def test_strips_private_limited(self):
        assert normalize_company("Arbisoft Private Limited") == "Arbisoft"

    def test_strips_inc(self):
        assert normalize_company("Google Inc.") == "Google"

    def test_strips_llc(self):
        assert normalize_company("Acme LLC") == "Acme"

    def test_html_entities(self):
        assert normalize_company("Foo &amp; Bar Ltd") == "Foo & Bar"

    def test_collapses_whitespace(self):
        assert normalize_company("  Big   Company   Ltd  ") == "Big Company"

    def test_no_suffix(self):
        assert normalize_company("Devsinc") == "Devsinc"


class TestDisplayCompany:
    def test_preserves_suffix(self):
        assert display_company("Systems Pvt. Ltd.") == "Systems Pvt. Ltd."

    def test_unescapes_html(self):
        assert display_company("Foo &amp; Bar") == "Foo & Bar"


class TestNormalizeTitle:
    def test_strips_urgent_tag(self):
        assert normalize_title("Software Engineer (URGENT)") == "Software Engineer"

    def test_strips_hiring_tag(self):
        assert normalize_title("React Dev [Hiring]") == "React Dev"

    def test_strips_new_tag(self):
        assert normalize_title("Backend Engineer (NEW)") == "Backend Engineer"

    def test_no_noise(self):
        assert normalize_title("Full Stack Developer") == "Full Stack Developer"

    def test_html_entities(self):
        assert normalize_title("C++ &amp; Python Developer") == "C++ & Python Developer"


class TestDisplayTitle:
    def test_strips_noise(self):
        assert display_title("Engineer (URGENT)") == "Engineer"


class TestNormalizeLocation:
    def test_lahore_alias(self):
        assert normalize_location("LHR") == "Lahore"

    def test_lahore_full(self):
        assert normalize_location("Lahore, Pakistan") == "Lahore"

    def test_islamabad_alias(self):
        assert normalize_location("ISB") == "Islamabad"

    def test_karachi_alias(self):
        assert normalize_location("KHI") == "Karachi"

    def test_rawalpindi(self):
        assert normalize_location("Rawalpindi, PK") == "Rawalpindi"

    def test_unknown_location(self):
        assert normalize_location("") == "Unknown"

    def test_other_location_passthrough(self):
        assert normalize_location("Dubai, UAE") == "Dubai, UAE"


class TestValidateUrl:
    def test_accepts_https(self):
        assert validate_url("https://example.com/job/1") == "https://example.com/job/1"

    def test_accepts_http(self):
        assert validate_url("http://example.com") == "http://example.com"

    def test_rejects_javascript(self):
        assert validate_url("javascript:alert(1)") is None

    def test_rejects_data(self):
        assert validate_url("data:text/html,<h1>hi</h1>") is None

    def test_rejects_file(self):
        assert validate_url("file:///etc/passwd") is None

    def test_rejects_empty(self):
        assert validate_url("") is None

    def test_rejects_no_netloc(self):
        assert validate_url("https://") is None

    def test_strips_whitespace(self):
        assert validate_url("  https://example.com  ") == "https://example.com"


class TestNormalizeDate:
    def test_iso_date(self):
        assert normalize_date("2026-12-04") == "2026-12-04"

    def test_iso_datetime(self):
        assert normalize_date("2026-12-04T10:00:00") == "2026-12-04"

    def test_iso_datetime_z(self):
        assert normalize_date("2026-12-04T10:00:00Z") == "2026-12-04"

    def test_human_month_day_year(self):
        assert normalize_date("Dec 04, 2026") == "2026-12-04"

    def test_human_day_month_year(self):
        assert normalize_date("04 Dec 2026") == "2026-12-04"

    def test_slash_dmy(self):
        assert normalize_date("04/12/2026") == "2026-12-04"

    def test_today(self):
        assert normalize_date("today") == date.today().isoformat()

    def test_just_now(self):
        assert normalize_date("just now") == date.today().isoformat()

    def test_empty(self):
        assert normalize_date("") == ""

    def test_unparsable(self):
        assert normalize_date("not a date") == ""


class TestSanitizeDescription:
    def test_strips_html(self):
        assert sanitize_description("<p>Hello <b>world</b></p>") == "Hello world"

    def test_unescapes_entities(self):
        assert sanitize_description("Foo &amp; Bar") == "Foo & Bar"

    def test_caps_length(self):
        long = "a" * 5000
        result = sanitize_description(long)
        assert len(result) == 2003  # 2000 + "..."
        assert result.endswith("...")

    def test_collapses_whitespace(self):
        assert sanitize_description("hello    world") == "hello world"

    def test_empty(self):
        assert sanitize_description("") == ""


class TestNormalizeLocationWordBoundaries:
    """QA H6: aliases must match whole words, not substrings of foreign places."""

    @pytest.mark.parametrize("raw", ["Lisbon, Portugal", "Wisbech, UK", "Nakhichevan"])
    def test_foreign_places_not_mapped(self, raw):
        assert normalize_location(raw) == raw

    @pytest.mark.parametrize("raw,expected", [
        ("LHR", "Lahore"), ("Gulberg, Lahore", "Lahore"), ("ISB / RWP", "Islamabad"),
        ("Remote - Pakistan", "Pakistan"), ("Karachi, Sindh", "Karachi"),
    ])
    def test_pakistani_aliases_still_mapped(self, raw, expected):
        assert normalize_location(raw) == expected

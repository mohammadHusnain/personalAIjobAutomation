"""Field normalization — pure functions for cleaning raw listing data (PRD §8.3)."""

from __future__ import annotations

import html
import re
import unicodedata
from datetime import date, datetime
from urllib.parse import urlparse


# ---------------------------------------------------------------------------
# Company name
# ---------------------------------------------------------------------------

_COMPANY_SUFFIXES = re.compile(
    r"\s*\b(pvt\.?\s*ltd\.?|private\s+limited|limited|ltd\.?|inc\.?|"
    r"llc|corp\.?|corporation|co\.?|plc)\s*$",
    re.IGNORECASE,
)


def normalize_company(raw: str) -> str:
    """Clean company name for dedup: strip suffixes, collapse whitespace."""
    s = html.unescape(raw).strip()
    s = re.sub(r"\s+", " ", s)
    s = _COMPANY_SUFFIXES.sub("", s)
    return s.strip()


def display_company(raw: str) -> str:
    """Clean company name for display only."""
    s = html.unescape(raw).strip()
    return re.sub(r"\s+", " ", s)


# ---------------------------------------------------------------------------
# Job title
# ---------------------------------------------------------------------------

_TITLE_NOISE = re.compile(
    r"\s*[\(\[]\s*(urgent|immediate|asap|hiring|new|hot)\s*[\)\]]",
    re.IGNORECASE,
)


def normalize_title(raw: str) -> str:
    """Clean title for dedup: strip noise tags, collapse whitespace."""
    s = html.unescape(raw).strip()
    s = _TITLE_NOISE.sub("", s)
    return re.sub(r"\s+", " ", s).strip()


def display_title(raw: str) -> str:
    """Clean title for display only."""
    s = html.unescape(raw).strip()
    s = _TITLE_NOISE.sub("", s)
    return re.sub(r"\s+", " ", s).strip()


# ---------------------------------------------------------------------------
# Location
# ---------------------------------------------------------------------------

_LOCATION_ALIASES: dict[str, str] = {
    "lhr": "Lahore",
    "lahore": "Lahore",
    "isb": "Islamabad",
    "islamabad": "Islamabad",
    "rwp": "Rawalpindi",
    "rawalpindi": "Rawalpindi",
    "khi": "Karachi",
    "karachi": "Karachi",
    "pakistan": "Pakistan",
}


def normalize_location(raw: str) -> str:
    """Normalize location: map aliases to canonical Pakistani city names."""
    s = html.unescape(raw).strip()
    s = re.sub(r"\s+", " ", s)
    lower = s.lower()
    for alias, canonical in _LOCATION_ALIASES.items():
        if re.search(rf"\b{alias}\b", lower):
            return canonical
    if not s:
        return "Unknown"
    return s


# ---------------------------------------------------------------------------
# URL validation
# ---------------------------------------------------------------------------

_ALLOWED_SCHEMES = {"http", "https"}


def validate_url(url: str) -> str | None:
    """Return url if http/https; None otherwise. Rejects javascript:, file:, data:."""
    url = url.strip()
    if not url:
        return None
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    if parsed.scheme.lower() not in _ALLOWED_SCHEMES:
        return None
    if not parsed.netloc:
        return None
    return url


# ---------------------------------------------------------------------------
# Date
# ---------------------------------------------------------------------------

_DATE_FORMATS = [
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%dT%H:%M:%S.%fZ",
    "%Y-%m-%d",
    "%d %b %Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%d-%m-%Y",
]


def normalize_date(raw: str) -> str:
    """Parse various date formats → ISO YYYY-MM-DD. Returns '' if unparsable."""
    s = raw.strip()
    if not s:
        return ""
    lower = s.lower()
    if "today" in lower or "just now" in lower:
        return date.today().isoformat()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date().isoformat()
    except (ValueError, TypeError):
        pass
    return ""


# ---------------------------------------------------------------------------
# Description
# ---------------------------------------------------------------------------

_HTML_TAG_RE = re.compile(r"<[^>]+>")
MAX_DESCRIPTION_LENGTH = 2000


def sanitize_description(raw: str) -> str:
    """Strip HTML, unescape entities, normalize whitespace, cap length, NFC normalize."""
    s = html.unescape(raw)
    s = _HTML_TAG_RE.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = unicodedata.normalize("NFC", s)
    if len(s) > MAX_DESCRIPTION_LENGTH:
        s = s[:MAX_DESCRIPTION_LENGTH] + "..."
    return s

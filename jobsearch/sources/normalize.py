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
# Posting timestamp (with precision)
# ---------------------------------------------------------------------------

PRECISION_DATETIME, PRECISION_DATE, PRECISION_UNKNOWN = "datetime", "date", "unknown"

_DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_EPOCH_RE = re.compile(r"^\d{10}(\d{3})?$")


def normalize_timestamp(raw: str, tz_name: str = "Asia/Karachi") -> tuple[str, str]:
    """Parse a posting date/time into (UTC ISO string, precision).

    - Full timestamps keep their time; a missing offset is taken as UTC (what the APIs use).
    - Date-only values become 00:00 on that date in tz_name (the earliest possible moment,
      so a date-only job never looks newer than it can be).
    - Anything unparsable returns ("", "unknown"). Nothing is guessed.
    """
    from datetime import timezone as _tz
    from zoneinfo import ZoneInfo

    s = (raw or "").strip()
    if not s:
        return "", PRECISION_UNKNOWN
    if _EPOCH_RE.match(s):
        n = int(s)
        dt = datetime.fromtimestamp(n / 1000 if len(s) == 13 else n, tz=_tz.utc)
        return dt.isoformat(timespec="seconds"), PRECISION_DATETIME
    if "T" in s or re.match(r"^\d{4}-\d{2}-\d{2}\s+\d{1,2}:\d{2}", s):
        cleaned = re.sub(r"\s+UTC$", "+00:00", s.replace("Z", "+00:00"))
        try:
            dt = datetime.fromisoformat(cleaned.replace(" ", "T", 1))
        except ValueError:
            dt = None
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=_tz.utc)
            return dt.astimezone(_tz.utc).isoformat(timespec="seconds"), PRECISION_DATETIME
    day = s[:10] if _DATE_ONLY_RE.match(s[:10]) else normalize_date(s)
    if not day:
        return "", PRECISION_UNKNOWN
    try:
        local = datetime.fromisoformat(day).replace(tzinfo=ZoneInfo(tz_name))
    except (ValueError, KeyError):
        return "", PRECISION_UNKNOWN
    return local.astimezone(_tz.utc).isoformat(timespec="seconds"), PRECISION_DATE


# ---------------------------------------------------------------------------
# Canonical URL (for dedup)
# ---------------------------------------------------------------------------

_TRACKING_PARAMS = re.compile(r"^(utm_\w+|gh_src|ref|refid|source|src|trk|trackingid|lever-source|lever-via|"
                              r"fbclid|gclid|mc_cid|mc_eid)$", re.IGNORECASE)


def canonicalize_url(url: str) -> str:
    """Stable form of a posting URL: lowercase scheme/host, no fragment, no tracking params,
    no trailing slash. Returns '' for invalid URLs."""
    from urllib.parse import parse_qsl, urlencode, urlunparse

    valid = validate_url(url or "")
    if not valid:
        return ""
    p = urlparse(valid)
    query = urlencode(sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=False)
                             if not _TRACKING_PARAMS.match(k)))
    path = p.path.rstrip("/") or "/"
    host = p.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return urlunparse((p.scheme.lower(), host, path, "", query, ""))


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

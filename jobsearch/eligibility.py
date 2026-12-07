"""Strict eligibility rules: role category, location and experience (deterministic, no I/O).

A job must pass every layer to reach the primary results:
  role     - frontend / backend / fullstack / product engineering titles only
  duties   - the description must not be mainly management/sales work
  location - Lahore onsite, Lahore hybrid, or remote open to Pakistan
  experience - 0-2 years; "2+" or more is rejected; unstated must show an entry-level signal

decision: "eligible" | "unverified" (could not be confirmed, kept out of primary results)
          | "rejected" (fails a rule, never shown as a match).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .config import Config
    from .models import Job

ELIGIBLE, UNVERIFIED, REJECTED = "eligible", "unverified", "rejected"
CATEGORIES = ("frontend", "backend", "fullstack", "product")
LOCATION_CLASSES = ("lahore_onsite", "lahore_hybrid", "remote_pk")


@dataclass
class Eligibility:
    decision: str
    category: str = ""
    location_class: str = ""
    rejections: list[tuple[str, str]] = field(default_factory=list)  # (kind, reason)
    unverified: list[tuple[str, str]] = field(default_factory=list)

    @property
    def reasons(self) -> list[str]:
        return [r for _, r in self.rejections or self.unverified]

    @property
    def summary(self) -> str:
        return "; ".join(self.reasons)


def _rx(*parts: str) -> re.Pattern[str]:
    return re.compile("|".join(parts), re.IGNORECASE)


# ---------------------------------------------------------------- layer 2: title

_NON_ENGINEERING = _rx(
    r"\bmanag(?:er|ers|ement|ing)\b", r"\bdirector\b", r"\bhead\s+of\b", r"\bvp\b", r"\bvice\s+president\b",
    r"\bchief\b", r"\bsales\b", r"\bpre[\s-]?sales\b", r"\baccount(?:s|ant|ing)?\b", r"\bbusiness\b",
    r"\bbdr\b", r"\bsdr\b", r"\bgtm\b", r"\bgo[\s-]to[\s-]market\b", r"\bmarketing\b", r"\bgrowth\b",
    r"\bcustomer\b", r"\bcsm\b", r"\bsupport\b", r"\bsuccess\b", r"\btalent\b", r"\brecruit", r"\bhr\b",
    r"\bhuman\s+resources\b", r"\bpeople\b", r"\blegal\b", r"\bcounsel\b", r"\bcontracts?\b",
    r"\bfinance\b", r"\bfinancial\b", r"\bprocurement\b", r"\boperations\b", r"\bdetection\b",
    r"\bresponse\b", r"\bsecurity\b", r"\bsoc\b", r"\bpentest", r"\banalyst\b", r"\bdata\s+entry\b",
    r"\badmin(?:istrat\w*)?\b", r"\bassistant\b", r"\bdesign(?:er)?\b", r"\bscrum\b", r"\bproject\b",
    r"\bprogram(?:me)?\s+(?:manager|lead)\b", r"\bproduct\s+(?:manager|owner|marketing|operations|lead|"
    r"specialist|designer|design)\b", r"\bpartner(?:ship)?s?\b", r"\bstrateg", r"\brenewals?\b",
    r"\bconsultant\b", r"\bcoordinat", r"\bexecutive\b", r"\bspecialist\b", r"\bdeveloper\s+relations\b",
    r"\bdevrel\b", r"\bevangelist\b", r"\badvocate\b", r"\bcommunity\b", r"\bcontent\b", r"\bwriter\b",
    r"\beditor\b", r"\banimator\b", r"\btechnician\b", r"\bofficer\b", r"\bsolutions?\s+(?:engineer|architect)\b",
    r"\bforward\s+deployed\b", r"\bdeployment\b", r"\btalent\s+pool\b", r"\bscraper\b",
)

_TOO_SENIOR = _rx(
    r"\bsenior\b", r"\bsr\b\.?", r"\bstaff\b", r"\bprincipal\b", r"\blead\b", r"\bleader\b",
    r"\barchitect\b", r"\bmid[\s-]?level\b", r"\bmid[\s-]senior\b", r"\bdirector\b", r"\bhead\b",
    r"\bexpert\b", r"\bdistinguished\b",
)

_OFF_LIST = _rx(
    r"\bqa\b", r"\bsqa\b", r"\btest(?:er|ing)?\b", r"\bquality\b", r"\bdevops\b", r"\bfinops\b",
    r"\bsre\b", r"\bsite\s+reliability\b", r"\bplatform\b", r"\binfrastructure\b", r"\bcloud\b",
    r"\bdata\s+(?:engineer|scien\w*|analy\w*)\b", r"\bmachine\s+learning\b", r"\bml\b",
    r"\bai\b(?![\s-]+(?:assisted|powered|enabled|tools?)\b)",
    r"\bllm\b", r"\bnlp\b", r"\bmobile\b", r"\bios\b", r"\bandroid\b", r"\breact\s+native\b",
    r"\bflutter\b", r"\bembedded\b", r"\bfirmware\b", r"\bgame\b", r"\bunity\b", r"\bwordpress\b",
    r"\bshopify\b", r"\bseo\b", r"\bblockchain\b", r"\bnetwork(?:ing)?\b", r"\bdatabase\b", r"\bdba\b",
    r"\bperformance\s+engineer\b", r"\bcontainer\b", r"\bsdk\b", r"\bautomation\b",
)

_CATEGORY_TITLES: dict[str, re.Pattern[str]] = {
    "fullstack": _rx(r"\bfull[\s-]?stack\b", r"\bmern\b", r"\bmean\s+stack\b",
                     r"\bweb\s+application\s+(?:developer|engineer)\b", r"\breact\b.*\bnode", r"\bnode\b.*\breact\b"),
    "frontend": _rx(r"\bfront[\s-]?end\b", r"\breact(?:\.?js)?\b", r"\bnext\.?js\b", r"\bjavascript\b",
                    r"\btypescript\b", r"\bui\s+(?:engineer|developer)\b", r"\bvue(?:\.?js)?\b", r"\bangular\b"),
    "backend": _rx(r"\bback[\s-]?end\b", r"\bnode(?:\.?js)?\b", r"\bdjango\b", r"\bexpress(?:\.?js)?\b",
                   r"\bpython\s+(?:backend\s+)?(?:developer|engineer)\b", r"\bapi\s+(?:developer|engineer)\b"),
    "product": _rx(r"\bproduct\s+engineer\b", r"\bsoftware\s+product\s+engineer\b",
                   r"\bproduct\s+software\s+engineer\b",
                   r"\bproduct\s+development\s+engineer\b", r"\bsoftware\s+development\s+engineer\b", r"\bsde\b",
                   r"\bapplication\s+development\s+engineer\b"),
}

_GENERIC_TITLE = _rx(r"\bsoftware\s+(?:engineer|developer)\b", r"\bweb\s+(?:developer|engineer)\b",
                     r"\bapplication\s+(?:developer|engineer)\b", r"\bprogrammer\b")

# ---------------------------------------------------------------- layer 3: description

_FRONTEND_TERMS = _rx(r"\breact(?:\.?js)?\b", r"\bnext\.?js\b", r"\bfront[\s-]?end\b", r"\bvue\b",
                      r"\bangular\b", r"\bhtml\b", r"\bcss\b", r"\btailwind\b", r"\bredux\b")
_BACKEND_TERMS = _rx(r"\bnode(?:\.?js)?\b", r"\bexpress(?:\.?js)?\b", r"\bback[\s-]?end\b", r"\bdjango\b",
                     r"\bflask\b", r"\bfastapi\b", r"\brest(?:ful)?\b", r"\bapis?\b", r"\bgraphql\b",
                     r"\bmongodb\b", r"\bpostgres(?:ql)?\b", r"\bmysql\b", r"\bsql\b", r"\bruby\b",
                     r"\brails\b", r"\bror\b", r"\bphp\b", r"\blaravel\b", r"\bjava\b", r"\bspring\b",
                     r"\.net\b", r"\bgolang\b", r"\bmicroservices?\b")
_FULLSTACK_TERMS = _rx(r"\bfull[\s-]?stack\b", r"\bmern\b")
_HANDS_ON_TERMS = _rx(r"\bjavascript\b", r"\btypescript\b", r"\bpython\b", r"\bweb\s+app", r"\bcode\b",
                      r"\bcoding\b", r"\bbuild(?:ing)?\b", r"\bdevelop(?:ing)?\b", r"\bimplement",
                      r"\bfeatures?\b", r"\bdebug", r"\bgit\b", r"\bunit\s+tests?\b")
_PRODUCT_WORK = _rx(r"\bsoftware\s+products?\b", r"\bproduct\s+features?\b", r"\bapplication\s+features?\b",
                    r"\b(?:web|software)\s+applications?\b")
_MANAGEMENT_TERMS = _rx(r"\bproduct\s+management\b", r"\broadmaps?\b", r"\bstakeholders?\b",
                        r"\bgo[\s-]to[\s-]market\b", r"\bquotas?\b", r"\bpeople\s+management\b",
                        r"\bdirect\s+reports\b", r"\bmanage\s+(?:a|the)\s+team\b", r"\bpipeline\s+generation\b",
                        r"\bprospect", r"\bcustomer\s+success\b", r"\bmarket\s+research\b", r"\bprd\b",
                        r"\bproduct\s+requirements\b", r"\bbudget\b")

# ---------------------------------------------------------------- layer 4: location

_PK_CITIES = ("lahore", "islamabad", "rawalpindi", "karachi", "faisalabad", "multan", "peshawar",
              "quetta", "gujranwala", "sialkot", "abbottabad", "sargodha", "bahawalpur")
_PK_SIGNAL = _rx(r"\bpakistan\b", r"\bpk\b", *(rf"\b{c}\b" for c in _PK_CITIES))
_WORLDWIDE = _rx(r"\bworld\s*wide\b", r"\banywhere\b", r"\bglobal(?:ly)?\b", r"\ball\s+countries\b")
# In free text "worldwide" must be about who can apply, not "customers worldwide".
_WORLDWIDE_DESC = _rx(
    r"\b(?:remote|work|working|hire|hiring|candidates?|applicants?|based|located|live|living)\b"
    r"\W+(?:\w+\W+){0,4}?(?:world\s*wide|anywhere|globally|any\s+country)\b",
    r"\bpakistan\b",
)
_MAYBE_PK_REGION = _rx(r"\bapac\b", r"\basia\b", r"\bsouth\s+asia\b", r"\bmena\b", r"\bmiddle\s+east\b")
_HYBRID_DESC = _rx(r"\bhybrid\s+(?:work|working|role|model|position|setup|arrangement|schedule)\b")
_REMOTE_WORD = re.compile(r"\bremote\b|\bwork\s+from\s+home\b|\bwfh\b|\btelecommut", re.IGNORECASE)
_LOCATION_FILLER = re.compile(r"\b(?:remote|fully|work\s+from\s+home|wfh|anywhere)\b|100%|[-–,|/()]", re.I)

# ---------------------------------------------------------------- layer 5: experience

_ENTRY_SIGNAL = _rx(r"\bintern(?:ship)?\b", r"\btrainee\b", r"\bfresh(?:er|\s*grad(?:uate)?s?)\b",
                    r"\bnew\s+grad", r"\bgraduate\b", r"\bentry[\s-]level\b", r"\bjunior\b", r"\bjr\b\.?",
                    r"\bassociate\b", r"\bno\s+(?:prior\s+)?experience\b")
_ENTRY_DESC_SIGNAL = _rx(r"\bfresh(?:er|\s*grad(?:uate)?s?)\b", r"\bnew\s+grad", r"\bentry[\s-]level\b",
                         r"\bno\s+(?:prior\s+)?experience\s+(?:required|needed)\b")
_SENIOR_EXPERIENCE_LABEL = _rx(r"\bsenior\b", r"\bmid\b", r"\bexperienced\b", r"\blead\b", r"\bdirector\b",
                               r"\bexecutive\b", r"\bmanager\b", r"\bexpert\b")


def _filters(config: Any) -> dict[str, Any]:
    f = getattr(getattr(config, "settings", None), "filters", None)
    return f if isinstance(f, dict) else {}


def _onsite_city(config: Any) -> str:
    city = _filters(config).get("onsite_city")
    if not isinstance(city, str) or not city.strip():
        base = getattr(getattr(config, "profile", None), "locations", None)
        city = base.get("base", "Lahore") if isinstance(base, dict) else "Lahore"
    return city.split(",")[0].strip().lower() or "lahore"


# ---------------------------------------------------------------- layers


def _count(pattern: re.Pattern[str], text: str) -> int:
    return len({m.group(0).lower() for m in pattern.finditer(text)})


def classify_role(title: str, description: str) -> tuple[str, str, str]:
    """(category, decision, reason). Category is '' unless the title/description fits a target role."""
    t = title or ""
    for pattern, why in ((_NON_ENGINEERING, "not a software development role"),
                         (_TOO_SENIOR, "seniority above 0-2 years"),
                         (_OFF_LIST, "engineering role outside frontend/backend/full-stack/product")):
        m = pattern.search(t)
        if m:
            return "", REJECTED, f"{why} ('{m.group(0).strip()}' in title)"

    desc = description or ""
    category = next((c for c in ("fullstack", "product", "frontend", "backend")
                     if _CATEGORY_TITLES[c].search(t)), "")
    fe, be, fs = _count(_FRONTEND_TERMS, desc), _count(_BACKEND_TERMS, desc), _count(_FULLSTACK_TERMS, desc)
    hands_on = fe + be + fs + _count(_HANDS_ON_TERMS, desc)
    mgmt = _count(_MANAGEMENT_TERMS, desc)

    if desc and mgmt >= 2 and mgmt > hands_on:
        return category, REJECTED, "description is mainly management/business work, not hands-on engineering"

    if category:
        if category == "product" and not desc:
            return category, UNVERIFIED, "product engineering duties not verifiable (no description)"
        return category, ELIGIBLE, ""

    if _GENERIC_TITLE.search(t):
        if not desc:
            return "", UNVERIFIED, "generic title and no description to confirm frontend/backend work"
        if fs or (fe and be):
            category = "fullstack"
        elif fe:
            category = "frontend"
        elif be:
            category = "backend"
        elif _count(_HANDS_ON_TERMS, desc) >= 3 and _PRODUCT_WORK.search(desc):
            category = "product"  # hands-on coding on software products/applications
        if category:
            return category, ELIGIBLE, ""
        return "", UNVERIFIED, "description does not confirm frontend/backend/full-stack/product work"

    return "", REJECTED, "title is not a frontend/backend/full-stack/product engineering role"


def classify_location(job: Job, config: Any) -> tuple[str, str, str]:
    """(location_class, decision, reason)."""
    city = _onsite_city(config)
    loc = job.location or ""
    loc_l = loc.lower()
    mode = (job.work_mode or "").lower()
    desc = job.description_summary or ""
    head = f"{job.title} {loc}"

    is_hybrid = "hybrid" in mode or "hybrid" in head.lower() or bool(_HYBRID_DESC.search(desc))
    is_remote = (mode == "remote" or bool(_REMOTE_WORD.search(loc))) and "hybrid" not in mode

    if is_remote and not ("hybrid" in loc_l):
        from .scoring import _REGION_LOCK
        lock = _REGION_LOCK.search(f"{head} {desc}")
        if lock:
            return "", REJECTED, f"remote role excludes Pakistan ('{lock.group(0).strip()}')"
        if _PK_SIGNAL.search(loc) or _WORLDWIDE.search(loc):
            return "remote_pk", ELIGIBLE, ""
        residue = re.sub(r"\s+", " ", _LOCATION_FILLER.sub(" ", loc)).strip()
        if residue and residue.lower() != "unknown":
            if _MAYBE_PK_REGION.search(residue) and not _MAYBE_PK_REGION.sub(" ", residue).strip():
                return "", UNVERIFIED, f"remote region '{residue}' may not include Pakistan"
            return "", REJECTED, f"remote role limited to '{residue}'"
        if _WORLDWIDE_DESC.search(desc):
            return "remote_pk", ELIGIBLE, ""
        return "", UNVERIFIED, "remote role does not say whether Pakistan-based applicants are accepted"

    in_city = re.search(rf"\b{re.escape(city)}\b", loc_l) is not None
    if is_hybrid:
        if in_city and _filters(config).get("allow_lahore_hybrid", True):
            return "lahore_hybrid", ELIGIBLE, ""
        return "", REJECTED, f"hybrid role outside {city.title()} ({loc or 'unknown'})"
    if in_city:
        return "lahore_onsite", ELIGIBLE, ""
    if not loc or loc_l in {"unknown", "pakistan"}:
        return "", UNVERIFIED, f"onsite city not stated ({loc or 'no location'})"
    if _PK_SIGNAL.search(loc):
        return "", REJECTED, f"onsite outside {city.title()} ({loc})"
    return "", REJECTED, f"onsite outside Pakistan ({loc})"


def classify_experience(job: Job, config: Any) -> tuple[str, str]:
    """(decision, reason) for the 0-2 year boundary."""
    from .scoring import describe_months, job_experience_months
    max_months = _filters(config).get("experience_months_max", 24)
    if not isinstance(max_months, (int, float)):
        max_months = 24
    months = job_experience_months(job)
    if months is not None:
        if months > max_months:
            return REJECTED, (f"requires more than {max_months / 12:g} years "
                              f"(found {describe_months(months)})")
        return ELIGIBLE, ""
    label = job.experience_range or ""
    m = _SENIOR_EXPERIENCE_LABEL.search(label)
    if m and not _ENTRY_SIGNAL.search(label):
        return REJECTED, f"experience level '{label}' is above entry level"
    if _ENTRY_SIGNAL.search(f"{job.title} {label}") or _ENTRY_DESC_SIGNAL.search(job.description_summary or ""):
        return ELIGIBLE, ""
    return UNVERIFIED, "experience requirement not stated"


def max_age_days(config: Any) -> int:
    settings = getattr(config, "settings", None)
    refresh = getattr(settings, "refresh", None)
    days = refresh.get("max_age_days", 30) if isinstance(refresh, dict) else 30
    return min(int(days), 30) if isinstance(days, (int, float)) else 30


def classify_date(job: Job, config: Any, now: datetime | None = None) -> tuple[str, str]:
    """(decision, reason): postings older than max_age_days (<= 30) are rejected; an unknown
    posting date can't be placed in any date window, so the job is unverified."""
    from .sources.normalize import normalize_timestamp
    posted_at = job.posted_at
    if not posted_at and job.posted_date:
        posted_at, _ = normalize_timestamp(job.posted_date, _tz_name(config))
    if not posted_at:
        return UNVERIFIED, "posting date unknown"
    try:
        posted = datetime.fromisoformat(posted_at)
    except ValueError:
        return UNVERIFIED, "posting date unreadable"
    if posted.tzinfo is None:
        posted = posted.replace(tzinfo=timezone.utc)
    now = now or datetime.now(timezone.utc)
    days = max_age_days(config)
    if posted < now - timedelta(days=days):
        return REJECTED, f"posted more than {days} days ago ({posted.date().isoformat()})"
    return ELIGIBLE, ""


def _tz_name(config: Any) -> str:
    tz = getattr(getattr(config, "settings", None), "timezone", None)
    return tz if isinstance(tz, str) and tz else "Asia/Karachi"


def evaluate(job: Job, config: Any, now: datetime | None = None, *, check_date: bool = True) -> Eligibility:
    """Run every layer and combine: any rejection wins, then any unverified, else eligible.

    check_date=False skips the posting-date layer (used where age is not the question,
    e.g. jobs already in the application workflow)."""
    result = Eligibility(decision=ELIGIBLE)
    category, decision, reason = classify_role(job.title, job.description_summary)
    result.category = category
    checks = [("role", decision, reason)]
    loc_class, decision, reason = classify_location(job, config)
    result.location_class = loc_class
    checks.append(("location", decision, reason))
    decision, reason = classify_experience(job, config)
    checks.append(("experience", decision, reason))
    if check_date:
        decision, reason = classify_date(job, config, now)
        checks.append(("date", decision, reason))

    for kind, decision, reason in checks:
        if decision == REJECTED:
            result.rejections.append((kind, reason))
        elif decision == UNVERIFIED:
            result.unverified.append((kind, reason))
    if result.rejections:
        result.decision = REJECTED
    elif result.unverified:
        result.decision = UNVERIFIED
    return result


def is_strict(config: Any) -> bool:
    """Strict filtering is on unless settings.yaml sets filters.strict_eligibility: false."""
    return _filters(config).get("strict_eligibility", True) is not False

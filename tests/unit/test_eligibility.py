"""Strict eligibility rules: role category, location and the 0-2 year experience boundary."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from jobsearch.eligibility import ELIGIBLE, REJECTED, UNVERIFIED, classify_experience, classify_role, evaluate
from jobsearch.models import Job
from jobsearch.scoring import check_hard_blockers, max_experience_months

ENG_DESC = ("You will build and maintain web application features with React, Next.js and TypeScript, "
            "write clean code, implement REST APIs in Node.js and debug production issues.")


def _cfg(**filters):
    base = {"experience_months_max": 24, "remote_requires_pakistan_eligible": True,
            "onsite_city": "Lahore", "allow_lahore_hybrid": True}
    base.update(filters)
    return SimpleNamespace(settings=SimpleNamespace(filters=base),
                           profile=SimpleNamespace(locations={"base": "Lahore, Pakistan"}))


CFG = _cfg()


RECENT = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat(timespec="seconds")


def _job(title, location="Lahore", experience="", desc=ENG_DESC, work_mode="", posted_at=RECENT):
    return Job(job_id="j1", dedup_key="k", company="Acme", title=title, location=location,
               experience_range=experience, description_summary=desc, work_mode=work_mode,
               posted_at=posted_at, posted_precision="datetime" if posted_at else "unknown")


# --------------------------------------------------------------- the 12 cases from the brief

BRIEF_CASES = [
    ("Engineering Manager", "Lahore", "5+ years", "", REJECTED),
    ("Strategic Customer Success Manager", "Lahore", "1 year", "", REJECTED),
    ("Product Manager", "Lahore", "1 year", "", REJECTED),
    ("Product Engineer", "Lahore", "1-2 years", "", ELIGIBLE),
    ("Frontend Engineer", "Lahore", "2+ years", "", REJECTED),
    ("React Developer", "Lahore", "1 year", "", ELIGIBLE),
    ("Full-Stack Developer", "Karachi", "2 years", "", REJECTED),
    ("Backend Engineer", "Islamabad", "1-2 years", "remote", ELIGIBLE),
    ("Frontend Developer", "Remote - Worldwide", "1 year", "remote", ELIGIBLE),
    ("Software Engineer", "Lahore", "3 years", "", REJECTED),
    ("Software Engineer", "Lahore", "", "", UNVERIFIED),
]


@pytest.mark.parametrize("title,location,exp,mode,expected", BRIEF_CASES)
def test_brief_examples(title, location, exp, mode, expected):
    assert evaluate(_job(title, location, exp, work_mode=mode), CFG).decision == expected


def test_brief_product_engineer_doing_product_management_rejected():
    desc = ("Own the product roadmap, run market research, write PRDs and product requirements, "
            "align stakeholders and drive go-to-market launches.")
    v = evaluate(_job("Product Engineer", experience="1 year", desc=desc), CFG)
    assert v.decision == REJECTED and "management" in v.summary


def test_brief_islamabad_remote_classified_remote_pk():
    v = evaluate(_job("Backend Engineer", "Islamabad", "1-2 years", work_mode="remote"), CFG)
    assert v.location_class == "remote_pk"


# --------------------------------------------------------------- roles

@pytest.mark.parametrize("title,category", [
    ("Junior Frontend Developer", "frontend"), ("Frontend Engineer", "frontend"),
    ("Software Engineer (Frontend)", "frontend"), ("React.js Developer", "frontend"),
    ("Next.js Developer", "frontend"), ("JavaScript Developer", "frontend"),
    ("TypeScript Developer", "frontend"), ("UI Engineer", "frontend"), ("Web Frontend Developer", "frontend"),
    ("Junior Backend Developer", "backend"), ("Backend Engineer", "backend"),
    ("Software Engineer (Backend)", "backend"), ("Node.js Developer", "backend"), ("NodeJS Engineer", "backend"),
    ("Python Backend Developer", "backend"), ("Django Developer", "backend"), ("API Developer", "backend"),
    ("Junior Full-Stack Developer", "fullstack"), ("Full Stack Engineer", "fullstack"),
    ("Software Engineer (Full Stack)", "fullstack"), ("MERN Stack Developer", "fullstack"),
    ("React and Node.js Developer", "fullstack"), ("Full-Stack JavaScript Developer", "fullstack"),
    ("Web Application Developer", "fullstack"),
    ("Product Engineer", "product"), ("Junior Product Engineer", "product"),
    ("Software Product Engineer", "product"), ("Product Development Engineer", "product"),
    ("Software Development Engineer", "product"), ("Application Development Engineer", "product"),
])
def test_allowed_titles(title, category):
    cat, decision, _ = classify_role(title, ENG_DESC)
    assert (cat, decision) == (category, ELIGIBLE)


@pytest.mark.parametrize("title", [
    "GTM Engineer", "GTM, Strategic Planning", "Business Development Executive", "Associate Business Developer",
    "Strategic CSM (East Coast)", "Strategic Customer Success Manager", "Customer Success Manager",
    "Talent Partner - North America", "Technical Recruiter", "HR Business Partner",
    "Legal Operations Specialist", "Detection & Response Lead", "Security Operations Analyst",
    "Engineering Manager", "Technical Project Manager", "Project Manager", "Product Manager - Auth",
    "Product Marketing Manager", "Product Operations Manager", "Product Owner", "Data Entry Operator",
    "IT Support Engineer", "Account Executive", "Sales Development Representative",
    "Senior Software Engineer", "Sr. Frontend Developer", "Staff Engineer", "Principal Engineer",
    "Lead Engineer", "Engineering Director", "Solutions Architect", "Software Architect",
    "Mid-Level React Developer", "Developer Relations Engineer", "Product Designer",
    "QA Engineer", "DevOps Engineer", "Site Reliability Engineer", "Data Engineer", "AI Engineer",
    "Machine Learning Engineer", "React Native Developer", "iOS Developer", "WordPress Developer",
])
def test_excluded_titles(title):
    _, decision, reason = classify_role(title, ENG_DESC)
    assert decision == REJECTED, reason


def test_generic_software_engineer_needs_engineering_description():
    assert classify_role("Software Engineer", ENG_DESC)[:2] == ("fullstack", ELIGIBLE)
    sales_desc = "Engage customers and prospects, own quota and pipeline generation with stakeholders."
    assert classify_role("Software Engineer", sales_desc)[1] == REJECTED
    # Vague descriptions can't confirm the role: kept out of primary results, not discarded.
    assert classify_role("Software Engineer", "Great culture and benefits.")[1] == UNVERIFIED
    assert classify_role("Software Engineer", "")[1] == UNVERIFIED
    assert classify_role("Junior Web Developer", "Looking for a junior React developer.")[:2] == (
        "frontend", ELIGIBLE)


def test_generic_software_engineer_building_products_is_product():
    desc = ("Help design, build and maintain reliable software products. Develop and test application "
            "features, write maintainable code, take part in code reviews and debugging.")
    assert classify_role("Software Engineer", desc)[:2] == ("product", ELIGIBLE)


def test_product_title_without_description_is_unverified():
    assert classify_role("Product Engineer", "")[1] == UNVERIFIED


def test_ai_assisted_wording_does_not_trigger_ai_exclusion():
    assert classify_role("Frontend Developer (AI-assisted development)", ENG_DESC)[1] == ELIGIBLE


# --------------------------------------------------------------- location

@pytest.mark.parametrize("location,mode,expected,loc_class", [
    ("Lahore", "", ELIGIBLE, "lahore_onsite"),
    ("Lahore, Pakistan", "onsite", ELIGIBLE, "lahore_onsite"),
    ("Karachi", "", REJECTED, ""),
    ("Islamabad", "", REJECTED, ""),
    ("Rawalpindi", "", REJECTED, ""),
    ("Gujranwala, Punjab, PK", "", REJECTED, ""),
    ("Riyadh, Saudi Arabia", "", REJECTED, ""),
    ("Lahore", "hybrid", ELIGIBLE, "lahore_hybrid"),
    ("Islamabad", "hybrid", REJECTED, ""),
    ("Remote, Hybrid (UK)", "remote", REJECTED, ""),
    ("Remote - Worldwide", "remote", ELIGIBLE, "remote_pk"),
    ("Remote, Global", "", ELIGIBLE, "remote_pk"),
    ("Pakistan", "remote", ELIGIBLE, "remote_pk"),
    ("Remote, Germany", "remote", REJECTED, ""),
    ("Remote, AMER", "remote", REJECTED, ""),
    ("Remote (EMEA)", "remote", REJECTED, ""),
    ("Remote - USA, Canada", "remote", REJECTED, ""),
    ("Remote, APAC", "remote", UNVERIFIED, ""),
    ("Remote", "remote", UNVERIFIED, ""),
    ("Pakistan", "", UNVERIFIED, ""),
    ("", "", UNVERIFIED, ""),
])
def test_locations(location, mode, expected, loc_class):
    v = evaluate(_job("React Developer", location, "1 year", work_mode=mode), CFG)
    assert v.decision == expected, v.summary
    assert v.location_class == loc_class


def test_plain_remote_with_pakistan_eligibility_in_description():
    desc = ENG_DESC + " We hire remote engineers from anywhere in the world."
    assert evaluate(_job("React Developer", "Remote", "1 year", desc, "remote"), CFG).decision == ELIGIBLE


def test_customers_worldwide_is_not_eligibility():
    desc = ENG_DESC + " Our product is used by customers worldwide."
    assert evaluate(_job("React Developer", "Remote", "1 year", desc, "remote"), CFG).decision == UNVERIFIED


def test_remote_us_only_in_description_rejected():
    desc = ENG_DESC + " Candidates must be located in the US."
    assert evaluate(_job("React Developer", "Remote", "1 year", desc, "remote"), CFG).decision == REJECTED


def test_hybrid_disabled_by_setting():
    cfg = _cfg(allow_lahore_hybrid=False)
    assert evaluate(_job("React Developer", "Lahore", "1 year", work_mode="hybrid"), cfg).decision == REJECTED


# --------------------------------------------------------------- experience

@pytest.mark.parametrize("experience,expected", [
    ("Fresh graduate", ELIGIBLE), ("0-1 years", ELIGIBLE), ("1-2 years", ELIGIBLE), ("2 years", ELIGIBLE),
    ("Up to 2 years", ELIGIBLE), ("0-2 years", ELIGIBLE), ("24 months", ELIGIBLE), ("Entry level", ELIGIBLE),
    ("Associate", ELIGIBLE), ("Internship", ELIGIBLE),
    ("2+ years", REJECTED), ("2 years+", REJECTED), ("At least 2 years", REJECTED),
    ("Minimum 2 years", REJECTED), ("2-3 years", REJECTED), ("3 years", REJECTED),
    ("3-5 years", REJECTED), ("4+ years", REJECTED), ("Mid-Senior level", REJECTED),
    ("mid level", REJECTED), ("experienced", REJECTED),
])
def test_experience_boundary(experience, expected):
    job = _job("React Developer", experience=experience, desc="Build React features.")
    assert classify_experience(job, CFG)[0] == expected


def test_unstated_experience_needs_entry_signal():
    assert classify_experience(_job("React Developer", desc="Build React features."), CFG)[0] == UNVERIFIED
    assert classify_experience(_job("Junior React Developer", desc="Build React features."), CFG)[0] == ELIGIBLE
    desc = "Build React features. Fresh graduates are welcome to apply."
    assert classify_experience(_job("React Developer", desc=desc), CFG)[0] == ELIGIBLE


def test_experience_in_description_is_used():
    desc = ENG_DESC + " Requirements: 3+ years of professional experience with React."
    assert evaluate(_job("Frontend Developer", experience="", desc=desc), CFG).decision == REJECTED


def test_plus_means_more_than():
    assert max_experience_months("2+ years") > 24
    assert max_experience_months("2 years") == 24
    assert max_experience_months("1-2 years") == 24
    assert max_experience_months("1-2+ years") > 24


# --------------------------------------------------------------- AI score can't override

def test_hard_blockers_include_role_and_location():
    blockers = check_hard_blockers(_job("Strategic CSM", "Remote, Germany", work_mode="remote"), CFG)
    assert any(b.startswith("role:") for b in blockers)
    assert any(b.startswith("location:") for b in blockers)


def test_eligible_job_has_no_blockers():
    assert check_hard_blockers(_job("React Developer", "Lahore", "1 year"), CFG) == []


def test_unverified_is_not_a_blocker():
    assert check_hard_blockers(_job("React Developer", "Remote", "1 year", work_mode="remote"), CFG) == []


def test_strict_can_be_turned_off():
    cfg = _cfg(strict_eligibility=False)
    assert check_hard_blockers(_job("Strategic CSM", "Lahore", "1 year"), cfg) == []

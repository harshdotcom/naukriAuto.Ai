"""Work at a Startup (Y Combinator) job data: fetching, parsing and filtering.

workatastartup.com is an Inertia.js app: every page embeds its data as JSON in a
``data-page`` attribute. We read jobs from that JSON instead of scraping text, so
locations, experience and descriptions are exact.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from typing import Any

BASE_URL = "https://www.workatastartup.com"
LOGIN_URL = "https://account.ycombinator.com/magic?continue=https%3A%2F%2Fwww.workatastartup.com%2F"

_DATA_PAGE = re.compile(r'data-page="([^"]*)"')
_COMPANY_PATH = re.compile(r"^(?:https://www\.workatastartup\.com)?/companies/([a-z0-9][a-z0-9-]*)/?$", re.I)
_JOB_PATH = re.compile(r"^(?:https://www\.workatastartup\.com)?/jobs/(\d+)/?$")

# Location aliases. Matching is on whole words, so "IN" never matches inside another word.
CITY_ALIASES: dict[str, tuple[str, ...]] = {
    "bengaluru": ("bengaluru", "bangalore"),
    "gurugram": ("gurugram", "gurgaon"),
    "delhi": ("delhi", "new delhi"),
    "noida": ("noida",),
    "mumbai": ("mumbai", "bombay"),
    "pune": ("pune",),
    "hyderabad": ("hyderabad",),
    "chennai": ("chennai", "madras"),
}
# A remote role counts only when India can take it: plain "Remote", or a region list naming India or the world.
REMOTE_OPEN_WORDS = ("india", "asia", "apac", "anywhere", "worldwide", "global", "international")
# Region entries are "City, State, Country" or just "Country"; only the LAST item is the country
# ("Indianapolis, IN, US" is Indiana, USA — not India).
REMOTE_INDIA_COUNTRIES = ("in", "ind", "india")


# ---------------------------------------------------------------- page data

def parse_page_data(page_html: str) -> dict[str, Any] | None:
    """Return the Inertia page object ({component, props, url, version}) embedded in a page."""
    match = _DATA_PAGE.search(page_html or "")
    if not match:
        return None
    try:
        return json.loads(html.unescape(match.group(1)))
    except json.JSONDecodeError:
        return None


def company_slug_from_href(href: str) -> str | None:
    match = _COMPANY_PATH.match((href or "").split("?")[0].split("#")[0])
    return match.group(1).lower() if match else None


def job_id_from_href(href: str) -> int | None:
    match = _JOB_PATH.match((href or "").split("?")[0].split("#")[0])
    return int(match.group(1)) if match else None


def job_url(job_id: int) -> str:
    return f"{BASE_URL}/jobs/{job_id}"


def company_url(slug: str) -> str:
    return f"{BASE_URL}/companies/{slug}"


# ---------------------------------------------------------------- location

def _words(text: str) -> set[str]:
    return {w for w in re.split(r"[^a-z]+", text.lower()) if w}


def _phrase_in(text: str, phrase: str) -> bool:
    return re.search(rf"(?<![a-z]){re.escape(phrase)}(?![a-z])", text.lower()) is not None


def location_matches(location: str, wanted: list[str]) -> list[str]:
    """Which of the wanted places ('bengaluru', 'gurugram', 'remote', …) a job location satisfies.

    ``location`` is YC's text, e.g. "Bengaluru, KA, IN / Remote (US)". Each " / " part is one option.
    "Remote (US)" or "Remote (Dallas, TX, US)" do not count as remote for India.
    """
    hits: list[str] = []
    parts = [p.strip() for p in (location or "").split("/") if p.strip()]
    for want in wanted:
        if want == "remote":
            for part in parts:
                m = re.match(r"^remote\b\s*(?:\((.*)\))?", part, re.I)
                if not m:
                    continue
                region = (m.group(1) or "").strip()
                countries = {e.split(",")[-1].strip().lower() for e in region.split(";") if e.strip()}
                if not region or _words(region) & set(REMOTE_OPEN_WORDS) or countries & set(REMOTE_INDIA_COUNTRIES):
                    hits.append("remote")
                    break
        else:
            aliases = CITY_ALIASES.get(want, (want,))
            if any(_phrase_in(part, alias) for part in parts for alias in aliases):
                hits.append(want)
    return hits


def parse_wanted_locations(raw: str) -> list[str]:
    """Normalise the YC_LOCATIONS setting ("Bengaluru, Gurugram, Remote") to canonical keys."""
    out: list[str] = []
    for item in re.split(r"[,;\n]+", raw or ""):
        name = item.strip().lower()
        if not name:
            continue
        canonical = next((key for key, aliases in CITY_ALIASES.items() if name in aliases), name)
        if canonical not in out:
            out.append(canonical)
    return out


# ---------------------------------------------------------------- other filters

def min_experience_years(raw: str | None) -> int | None:
    """'3+ years' → 3, 'Any (new grads ok)' → 0, missing → None."""
    if not raw:
        return None
    text = raw.strip().lower()
    if text.startswith("any") or "new grad" in text:
        return 0
    m = re.search(r"(\d+)", text)
    return int(m.group(1)) if m else None


def parse_keywords(raw: str) -> list[str]:
    return [k.strip().lower() for k in re.split(r"[,;\n]+", raw or "") if k.strip()]


def title_matches(title: str, keywords: list[str]) -> bool:
    if not keywords:
        return True
    return any(_phrase_in(title, k) for k in keywords)


# ---------------------------------------------------------------- job model

@dataclass
class Listing:
    """A job as listed on a company page (enough to filter before fetching details)."""
    job_id: int
    title: str
    location: str
    company_slug: str
    company_name: str
    job_type: str = ""
    min_experience: str = ""


@dataclass
class JobDetail:
    job_id: int
    title: str
    company: str
    company_slug: str
    location: str
    job_type: str
    salary: str
    equity: str
    min_experience: str
    visa: str
    skills: list[str]
    description: str
    company_one_liner: str
    founders: list[dict[str, str]] = field(default_factory=list)
    custom_questions: list[Any] = field(default_factory=list)
    raw_props_keys: list[str] = field(default_factory=list)

    @property
    def url(self) -> str:
        return job_url(self.job_id)

    def founder_first_names(self) -> list[str]:
        return [f["name"].split()[0] for f in self.founders if f.get("name")]

    def to_tracker(self) -> dict[str, Any]:
        """Fields for applications_db.upsert_job."""
        founders = self.founders[:3]
        return {
            "job_id": str(self.job_id),
            "title": self.title,
            "company": self.company,
            "url": self.url,
            "location": self.location,
            "experience": self.min_experience,
            "skills": ", ".join(self.skills),
            "job_description": self.description,
            "match_score": "",
            "recruiter_name": founders[0]["name"] if founders else "",
            "recruiter_role": "Founder" if founders else "",
            "recruiter_linkedin": founders[0].get("linkedin", "") if founders else "",
            "hiring_team": [
                {"name": f.get("name", ""), "role": "Founder", "linkedin": f.get("linkedin", "")} for f in founders
            ],
        }


def _html_to_text(fragment: str | None) -> str:
    if not fragment:
        return ""
    text = re.sub(r"<\s*(br|/p|/li|/h\d)\s*/?>", "\n", fragment, flags=re.I)
    text = re.sub(r"<li[^>]*>", "• ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def listings_from_company(page: dict[str, Any]) -> list[Listing]:
    company = (page.get("props") or {}).get("company") or {}
    slug = company.get("slug") or ""
    name = company.get("name") or slug
    out = []
    for j in company.get("jobs") or []:
        if not j.get("id"):
            continue
        out.append(Listing(
            job_id=int(j["id"]),
            title=j.get("title") or "",
            location=j.get("location") or "",
            company_slug=slug,
            company_name=name,
            job_type=j.get("jobType") or "",
            min_experience=j.get("minExperience") or "",
        ))
    return out


def job_from_page(page: dict[str, Any]) -> JobDetail | None:
    props = page.get("props") or {}
    job = props.get("job") or {}
    company = props.get("company") or {}
    if not job.get("id"):
        return None
    founders = [
        {"name": f.get("name") or "", "linkedin": f.get("linkedin") or ""}
        for f in (company.get("founders") or []) if f.get("name")
    ]
    return JobDetail(
        job_id=int(job["id"]),
        title=job.get("title") or "",
        company=company.get("name") or "",
        company_slug=company.get("slug") or "",
        location=job.get("location") or "",
        job_type=job.get("jobType") or "",
        salary=job.get("salaryRange") or "",
        equity=job.get("equityRange") or "",
        min_experience=job.get("minExperience") or "",
        visa=job.get("sponsorsVisa") or "",
        skills=list(job.get("skills") or []),
        description=_html_to_text(job.get("descriptionHtml")),
        company_one_liner=company.get("description") or "",
        founders=founders,
        custom_questions=list(props.get("customQuestions") or []),
        raw_props_keys=sorted(props.keys()),
    )

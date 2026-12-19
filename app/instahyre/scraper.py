import re
from typing import Any
from playwright.async_api import Locator, Page

from app.database.applications_db import build_linkedin_search_url, normalize_job_url

_EXP_RE = re.compile(r"(\d+\s*-\s*\d+\s*Years?|\d+\+?\s*Years?)", re.IGNORECASE)


def _clean(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def _clean_multiline(text: str | None) -> str:
    if not text:
        return ""
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    # Collapse excessive blank lines while preserving readable structure
    out: list[str] = []
    prev_blank = False
    for ln in lines:
        if not ln:
            if not prev_blank and out:
                out.append("")
            prev_blank = True
        else:
            out.append(ln)
            prev_blank = False
    return "\n".join(out).strip()


def extract_api_metadata(payload: Any) -> dict[str, dict[str, Any]]:
    """Best-effort parser for Instahyre opportunity JSON payloads captured passively."""
    results: dict[str, dict[str, Any]] = {}
    items = []
    if isinstance(payload, dict):
        for key in ("objects", "opportunities", "results", "data"):
            val = payload.get(key)
            if isinstance(val, list):
                items = val
                break
    elif isinstance(payload, list):
        items = payload

    for item in items:
        if not isinstance(item, dict):
            continue
        job = item.get("job") if isinstance(item.get("job"), dict) else item
        employer = item.get("employer") if isinstance(item.get("employer"), dict) else (
            job.get("employer") if isinstance(job.get("employer"), dict) else {}
        )
        recruiter = item.get("recruiter") if isinstance(item.get("recruiter"), dict) else (
            job.get("recruiter") if isinstance(job.get("recruiter"), dict) else {}
        )

        title = _clean(str(job.get("title") or job.get("job_title") or ""))
        company = _clean(str(employer.get("company_name") or employer.get("name") or job.get("company_name") or ""))
        if not title and not company:
            continue

        raw_opp_id = str(item.get("id") or "").strip()
        raw_job_id = str(job.get("id") or "").strip()
        jid = raw_job_id if raw_job_id not in ("", "-1", "0", "None") else (
            raw_opp_id if raw_opp_id not in ("", "-1", "0", "None") else ""
        )
        slug = str(job.get("slug") or item.get("slug") or "").strip()
        public_url = str(
            job.get("opportunity_url")
            or job.get("public_url")
            or job.get("url")
            or job.get("employer_profile_url")
            or item.get("url")
            or ""
        ).strip()
        if public_url:
            url = normalize_job_url(public_url, platform="instahyre")
        elif slug:
            url = f"https://www.instahyre.com/job-{slug.lstrip('/')}"
        else:
            url = ""

        rec_name = _clean(str(
            recruiter.get("name")
            or f"{recruiter.get('first_name', '')} {recruiter.get('last_name', '')}"
            or ""
        ))
        rec_role = _clean(str(recruiter.get("designation") or recruiter.get("title") or recruiter.get("headline") or ""))
        rec_li = _clean(str(recruiter.get("linkedin_url") or recruiter.get("linkedin") or recruiter.get("linkedin_profile") or ""))
        if rec_name and not rec_li:
            rec_li = build_linkedin_search_url(rec_name, company)

        skills_raw = job.get("skills") or job.get("keywords") or []
        if isinstance(skills_raw, list):
            skills = [
                _clean(str(s.get("name") if isinstance(s, dict) else s))
                for s in skills_raw
            ]
            skills = [s for s in skills if s]
        else:
            skills = [_clean(str(skills_raw))] if skills_raw else []

        locations_raw = job.get("locations") or job.get("location") or ""
        if isinstance(locations_raw, list):
            location = ", ".join(_clean(str(loc.get("name") if isinstance(loc, dict) else loc)) for loc in locations_raw if loc)
        else:
            location = _clean(str(locations_raw))

        min_exp = job.get("workex_min") or job.get("min_experience")
        max_exp = job.get("workex_max") or job.get("max_experience")
        exp = ""
        if min_exp is not None and max_exp is not None:
            exp = f"{min_exp}-{max_exp} Years"
        elif job.get("experience"):
            exp = _clean(str(job.get("experience")))

        jd = _clean_multiline(str(job.get("description") or job.get("job_description") or ""))
        match_score = _clean(str(item.get("match_score") or item.get("instamatch_score") or item.get("shortlist_chance") or ""))
        if not match_score and item.get("is_strong_match") is True:
            match_score = "HIGH"

        key = f"{company.lower()}|{title.lower()}"
        results[key] = {
            "job_id": jid,
            "title": title,
            "company": company,
            "url": url,
            "location": location,
            "experience": exp,
            "skills": skills,
            "recruiter_name": rec_name,
            "recruiter_role": rec_role,
            "recruiter_linkedin": rec_li,
            "job_description": jd,
            "match_score": match_score,
        }
    return results


async def find_opportunity_modal(page: Page) -> Locator | None:
    """Locate Instahyre's real opportunity modal (ignoring 0x0 hidden .application-modal wrappers)."""
    candidates = [
        '.candidate-apply-modal .application-modal-wrap',
        '.application-modal-block .application-modal-wrap',
        '.candidate-apply-modal .application-modal-block',
        '.modal-dialog:visible',
        '[role="dialog"]:visible',
    ]
    for sel in candidates:
        loc = page.locator(sel)
        try:
            cnt = await loc.count()
            for i in range(cnt):
                item = loc.nth(i)
                box = await item.bounding_box()
                if box and box["width"] > 300 and box["height"] > 200:
                    return item
        except Exception:
            continue
    return None


async def scrape_modal_job(
    page: Page,
    modal: Locator,
    api_meta_map: dict[str, dict[str, Any]] | None = None,
    fallback_url: str = "",
) -> dict[str, Any]:
    """Extract full opportunity details, recruiter info, LinkedIn link, skills, and JD from Instahyre modal."""
    raw = await modal.evaluate(
        """(root) => {
            const txt = (el) => el ? (el.innerText || el.textContent || '').trim() : '';
            const pick = (selectors) => {
                for (const s of selectors) {
                    const el = root.querySelector(s);
                    const v = txt(el);
                    if (v) return v;
                }
                return '';
            };

            const title = pick([
                'h1', 'h2', '.job-title', '.profile-info h1', '.profile-info h2',
                '.employer-job-name', '.job-header h1', '.job-header h2',
                '[ng-bind*="title"]', '[ng-bind*="job"]'
            ]);

            const company = pick([
                '.company-name', '.employer-name', '.company-title',
                '[ng-bind*="company_name"]', '[ng-bind*="employer.company_name"]',
                '.profile-info .subtitle', '.company-info h3', '.company-info h4'
            ]);

            // Exact verified recruiter card on Instahyre modal:
            // <div class="new-posted-by"><span class="rec-info"><span class="rec-name">...</span><span class="designation">...</span></span></div>
            let recruiterName = '';
            let recruiterRole = '';
            let recruiterLinkedin = '';

            const postedBy = root.querySelector('.new-posted-by');
            if (postedBy) {
                recruiterName = txt(postedBy.querySelector('.rec-name'));
                recruiterRole = txt(postedBy.querySelector('.designation'));
                if (!recruiterName) {
                    const lines = (postedBy.innerText || '').split('\\n').map(l => l.trim()).filter(Boolean);
                    if (lines.length >= 1) recruiterName = lines[0];
                    if (lines.length >= 2 && !recruiterRole) recruiterRole = lines.slice(1).join(' · ');
                }
                const li = postedBy.querySelector('a[href*="linkedin.com"]');
                if (li) recruiterLinkedin = li.getAttribute('href') || '';
            }

            if (!recruiterName) {
                const recContainer = root.querySelector(
                    '.recruiter-detail, .recruiter-info, .recruiter-card, .hiring-manager, [class*="recruiter"]'
                );
                if (recContainer) {
                    const lines = (recContainer.innerText || '')
                        .split('\\n')
                        .map(l => l.trim())
                        .filter(Boolean);
                    if (lines.length >= 1) recruiterName = lines[0];
                    if (lines.length >= 2) recruiterRole = lines.slice(1).join(' · ');
                    const li = recContainer.querySelector('a[href*="linkedin.com"]');
                    if (li) recruiterLinkedin = li.getAttribute('href') || '';
                }
            }

            if (!recruiterLinkedin) {
                const anyLi = root.querySelector('a[href*="linkedin.com/in/"]');
                if (anyLi) recruiterLinkedin = anyLi.getAttribute('href') || '';
            }

            // Location & Experience
            const location = pick([
                '.job-locations', '.location', '[class*="location"]', '[ng-bind*="location"]'
            ]);
            const experience = pick([
                '.experience', '[class*="experience"]', '[ng-bind*="workex"]'
            ]);

            // Match score badge (e.g. HIGH / MEDIUM / LOW)
            let matchScore = '';
            const fullText = root.innerText || '';
            const scoreMatch = fullText.match(/chances of being shortlisted[^\\n]*\\b(HIGH|MEDIUM|LOW)\\b/i)
                || fullText.match(/InstaMatch[^\\n]*\\b(HIGH|MEDIUM|LOW)\\b/i);
            if (scoreMatch) matchScore = scoreMatch[1].toUpperCase();

            // Skill chips
            const skillEls = Array.from(
                root.querySelectorAll('.tags li, .skill-tag, .skills span, .job-skills li, .job-skills span, [class*="skill"] span, [class*="tag"] li')
            );
            const skills = [];
            for (const el of skillEls) {
                const v = txt(el);
                if (v && v.length <= 32 && !skills.includes(v)) {
                    skills.push(v);
                }
            }

            // Job link inside modal (or slug link)
            let jobUrl = '';
            const jobLink = root.querySelector('a[href*="/job-"], a[href*="/candidate/opportunities"]');
            if (jobLink) {
                jobUrl = jobLink.getAttribute('href') || '';
            }

            // Full Job Description container
            const jdEl = root.querySelector(
                '.job-description, #job-description, .description-section, [ng-bind-html*="description"], [class*="job-desc"]'
            );
            const jobDescription = jdEl ? (jdEl.innerText || '').trim() : fullText;

            return {
                title,
                company,
                recruiterName,
                recruiterRole,
                recruiterLinkedin,
                location,
                experience,
                matchScore,
                skills,
                jobUrl,
                jobDescription,
                fullText,
            };
        }"""
    )

    title = _clean(raw.get("title"))
    company = _clean(raw.get("company"))
    # Clean trailing "at a Glance" if accidentally matched
    if company.lower().endswith("at a glance"):
        company = _clean(company[:-11])

    # Fall back to passive API metadata when available
    meta = {}
    if api_meta_map:
        meta = api_meta_map.get(f"{company.lower()}|{title.lower()}") or {}
        if not meta and title:
            for k, v in api_meta_map.items():
                if title.lower() in k:
                    meta = v
                    break

    final_title = title or meta.get("title") or "Unknown"
    final_company = company or meta.get("company") or "Unknown"

    experience = _clean(raw.get("experience")) or meta.get("experience") or ""
    if not experience:
        m = _EXP_RE.search(raw.get("fullText") or "")
        if m:
            experience = m.group(1)

    location = meta.get("location") or _clean(raw.get("location")) or ""
    if experience and experience in location:
        location = _clean(location.replace(experience, ""))
    match_score = _clean(raw.get("matchScore")) or meta.get("match_score") or ""
    skills = meta.get("skills") or [
        s for s in (raw.get("skills") or [])
        if not re.match(r"^\+\d+\s+more$", s, re.IGNORECASE)
    ]

    rec_name = _clean(raw.get("recruiterName")) or meta.get("recruiter_name") or ""
    rec_role = _clean(raw.get("recruiterRole")) or meta.get("recruiter_role") or ""
    rec_linkedin = _clean(raw.get("recruiterLinkedin")) or meta.get("recruiter_linkedin") or ""
    if rec_name and not rec_linkedin:
        # If designation specifies an agency (e.g. "Manager - Staffing at Pylon Management Consulting"),
        # search LinkedIn with that exact company for much higher accuracy.
        li_company = final_company
        at_match = re.search(r"\bat\s+(.+)$", rec_role, re.IGNORECASE)
        if at_match:
            li_company = _clean(at_match.group(1))
        rec_linkedin = build_linkedin_search_url(rec_name, li_company)

    jd = _clean_multiline(raw.get("jobDescription")) or meta.get("job_description") or ""
    # Trim oversized page chrome if we fell back to full modal text
    if len(jd) > 8000:
        jd = jd[:8000] + "\n..."

    job_url = normalize_job_url(
        raw.get("jobUrl") or meta.get("url") or fallback_url or page.url,
        platform="instahyre",
    )

    return {
        "platform": "instahyre",
        "job_id": meta.get("job_id") or "",
        "title": final_title,
        "company": final_company,
        "url": job_url,
        "location": location,
        "experience": experience,
        "match_score": match_score,
        "skills": skills,
        "recruiter_name": rec_name,
        "recruiter_role": rec_role,
        "recruiter_linkedin": rec_linkedin,
        "job_description": jd,
    }

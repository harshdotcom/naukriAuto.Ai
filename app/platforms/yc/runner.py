"""Work at a Startup (Y Combinator) bot.

1. Sign in (you do it once in the bot's browser; the session is kept).
2. Open your companies search URL and collect the companies it lists (scrolling for more).
3. Read each company's open jobs from the site's own page data and keep only those that match your
   locations (Bengaluru / Gurugram / Remote open to India by default), title keywords and experience.
4. Dry run: save matches to the tracker, with the note that would be sent. Live: apply with that note.
"""

from __future__ import annotations

import json
import random
from typing import Any

from playwright.async_api import async_playwright

from app.core import settings
from app.core.browser import open_browser
from app.core.human import human_delay
from app.core.paths import RESUME_PATH
from app.database.applications_db import has_applied_job, has_tracked_job, init_db, record_failed_job, upsert_job
from app.platforms.yc.apply import apply_to_job
from app.platforms.yc.jobs import (
    BASE_URL,
    JobDetail,
    Listing,
    company_slug_from_href,
    job_from_page,
    listings_from_company,
    location_matches,
    min_experience_years,
    parse_keywords,
    parse_wanted_locations,
    title_matches,
)
from app.platforms.yc.login import fetch_page_data, handle_yc_login
from app.platforms.yc.note import write_note
from app.services.email_digest import send_auto_digest_if_enabled

PLATFORM = "yc"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
_HREFS_JS = "els => els.map(e => e.getAttribute('href') || '')"


class Filters:
    def __init__(self) -> None:
        self.locations = parse_wanted_locations(settings.get_str("YC_LOCATIONS"))
        self.keywords = parse_keywords(settings.get_str("YC_TITLE_KEYWORDS"))
        self.max_exp = settings.get_int("YC_MAX_EXPERIENCE_YEARS")

    def describe(self) -> str:
        kw = ", ".join(self.keywords) if self.keywords else "any title"
        return f"locations={', '.join(self.locations) or 'any'} | titles={kw} | max experience={self.max_exp}y"

    def reject_reason(self, title: str, location: str, experience: str) -> str:
        """Which filter rejects the job ("location", "title", "experience"), or "" when it passes."""
        if self.locations and not location_matches(location, self.locations):
            return "location"
        if not title_matches(title, self.keywords):
            return "title"
        years = min_experience_years(experience)
        if years is not None and years > self.max_exp:
            return "experience"
        return ""


def _slugs_from_data(node: Any, out: list[str]) -> None:
    """Find company slugs anywhere in Inertia page data (lists of {slug, name, ...})."""
    if isinstance(node, dict):
        slug = node.get("slug")
        if isinstance(slug, str) and ("name" in node or "jobs" in node) and slug not in out:
            out.append(slug.lower())
        for value in node.values():
            _slugs_from_data(value, out)
    elif isinstance(node, list):
        for value in node:
            _slugs_from_data(value, out)


def _short_query(url: str) -> str:
    from urllib.parse import parse_qsl, urlsplit

    params = [f"{k}={v}" for k, v in parse_qsl(urlsplit(url).query) if v not in ("any", "") and k != "layout"]
    return "&".join(params) or "all"


async def collect_companies(page, url: str, limit: int, skip: set[str] | None = None) -> list[str]:
    """Company slugs listed on a companies search page, in page order, scrolling to load more."""
    skip = skip or set()
    await page.goto(url, wait_until="domcontentloaded", timeout=60000)
    await human_delay(3, 4.5)
    if not page.url.startswith(f"{BASE_URL}/companies"):
        print(f"⚠️ YC AutoAI: The companies page redirected to {page.url} — are you signed in?")
        return []

    slugs: list[str] = []
    try:
        raw = await page.get_attribute("[data-page]", "data-page", timeout=3000)
        if raw:
            _slugs_from_data(json.loads(raw).get("props") or {}, slugs)
            slugs[:] = [s for s in slugs if s not in skip]
    except Exception:
        pass

    idle_rounds = 0
    while len(slugs) < limit and idle_rounds < 4:
        before = len(slugs)
        for href in await page.eval_on_selector_all('a[href*="/companies/"]', _HREFS_JS):
            slug = company_slug_from_href(href)
            if slug and slug not in slugs and slug not in skip:
                slugs.append(slug)
        if len(slugs) >= limit:
            break
        more = page.locator('button:has-text("Load more"), button:has-text("Show more"), a:has-text("Load more")')
        try:
            if await more.count() > 0 and await more.first.is_visible():
                await more.first.click(timeout=4000)
        except Exception:
            pass
        await page.mouse.wheel(0, 2400)
        await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        await human_delay(1.6, 2.6)
        idle_rounds = idle_rounds + 1 if len(slugs) == before else 0
    return slugs[:limit]


async def company_listings(page, slug: str) -> list[Listing]:
    status, data = await fetch_page_data(page, f"/companies/{slug}")
    if status != 200 or not data:
        return []
    return listings_from_company(data)


async def job_detail(page, job_id: int) -> JobDetail | None:
    status, data = await fetch_page_data(page, f"/jobs/{job_id}")
    if status != 200 or not data:
        return None
    return job_from_page(data)


def _read_resume() -> str:
    try:
        return RESUME_PATH.read_text(encoding="utf-8")
    except OSError:
        return ""


async def run_yc_bot(max_applications: int | None = None, dry_run: bool = False) -> dict[str, Any]:
    settings.reload()
    init_db()
    if max_applications is None:
        max_applications = settings.get_int("YC_MAX_APPS")
    filters = Filters()
    max_companies = settings.get_int("YC_MAX_COMPANIES")
    note_template = settings.get_str("YC_NOTE_TEMPLATE")
    resume = _read_resume()

    llm = None
    if settings.is_set("GROQ_API_KEY") and resume.strip():
        from app.ai.llm import init_llm

        llm = init_llm()
    else:
        print("ℹ️ YC AutoAI: No Groq key or resume — notes will use your template (Settings → YC Work at a Startup).")

    done = 0
    failed = 0
    handed_off = 0
    skipped: dict[str, int] = {}
    results: list[dict[str, Any]] = []

    async with async_playwright() as p, open_browser(
        p,
        PLATFORM,
        viewport={"width": 1366, "height": 860},
        slow_mo=random.randint(30, 60),
        chromium_user_agent=USER_AGENT,
    ) as page:
        try:
            if not await handle_yc_login(page):
                return {"ok": False, "error": "Sign-in failed or timed out.", "applied": 0, "failed": 0}

            print(f"🔎 YC AutoAI: Filters — {filters.describe()}")
            companies: list[str] = []
            for url in settings.get_lines("YC_COMPANIES_URLS"):
                if len(companies) >= max_companies:
                    break
                found = await collect_companies(page, url, max_companies - len(companies), skip=set(companies))
                print(f"🏢 YC AutoAI: {len(found)} new companies from {url.split('?')[0]}?{_short_query(url)}")
                companies += found
            print(f"🏢 YC AutoAI: {len(companies)} companies to scan (dry_run={dry_run}, cap={max_applications}).")

            for c_index, slug in enumerate(companies, 1):
                if done >= max_applications:
                    break
                try:
                    listings = await company_listings(page, slug)
                except Exception as e:
                    print(f"⚠️ YC AutoAI: Could not read company '{slug}': {e}")
                    continue
                await human_delay(0.4, 0.9)

                for listing in listings:
                    if done >= max_applications:
                        break
                    why = filters.reject_reason(listing.title, listing.location, listing.min_experience)
                    if why:
                        skipped[why] = skipped.get(why, 0) + 1
                        continue

                    probe = {"job_id": str(listing.job_id)}
                    if has_applied_job(probe, platform=PLATFORM) or (dry_run and has_tracked_job(probe, platform=PLATFORM)):
                        skipped["already-tracked"] = skipped.get("already-tracked", 0) + 1
                        continue

                    detail = await job_detail(page, listing.job_id)
                    await human_delay(0.4, 0.9)
                    if detail is None:
                        print(f"⚠️ YC AutoAI: Could not open job {listing.job_id} at {listing.company_name}.")
                        continue
                    # Re-check against the full job page (it is the source of truth).
                    why = filters.reject_reason(detail.title, detail.location, detail.min_experience)
                    if why:
                        skipped[why] = skipped.get(why, 0) + 1
                        continue

                    where = ", ".join(location_matches(detail.location, filters.locations)) or detail.location
                    print(f"📄 YC AutoAI: [{c_index}/{len(companies)}] {detail.title} @ {detail.company} "
                          f"({detail.company_slug}) | {where} | {detail.min_experience or 'exp n/a'} | {detail.salary or 'salary n/a'}")

                    tracker = detail.to_tracker()
                    note, source = await write_note(llm, resume, detail, note_template)
                    note_block = f"Note to founders ({'AI' if source == 'ai' else 'template'}):\n{note}"

                    if dry_run:
                        upsert_job(tracker, status="external_portal",
                                   reason="Saved from YC dry run (review & apply)",
                                   source="bot", notes=note_block, platform=PLATFORM)
                        done += 1
                        results.append(tracker)
                        print(f"📝 YC AutoAI [DRY RUN]: Saved {done}/{max_applications} to the dashboard.")
                        continue

                    try:
                        outcome = await apply_to_job(page, detail, note)
                    except Exception as e:
                        outcome = None
                        record_failed_job(tracker, reason=f"Apply error: {e}", platform=PLATFORM)
                        failed += 1
                        print(f"⚠️ YC AutoAI: Error applying to {detail.title} @ {detail.company}: {e}")
                    if outcome is not None:
                        if outcome.status == "applied":
                            upsert_job(tracker, status="applied", reason=outcome.reason, source="bot",
                                       notes=note_block, platform=PLATFORM)
                            done += 1
                            results.append(tracker)
                            print(f"✅ YC AutoAI: Applied ({done}/{max_applications}): {detail.title} @ {detail.company}")
                        elif outcome.status == "external_portal":
                            upsert_job(tracker, status="external_portal", reason=outcome.reason, source="bot",
                                       notes=note_block, platform=PLATFORM)
                            handed_off += 1
                            print(f"↪️ YC AutoAI: Saved for you to finish: {detail.title} @ {detail.company} — {outcome.reason}")
                        else:
                            record_failed_job(tracker, reason=outcome.reason, platform=PLATFORM)
                            failed += 1
                            print(f"⚠️ YC AutoAI: {detail.title} @ {detail.company} — {outcome.reason}")
                    await human_delay(2.0, 4.0)

            print("\n📋 YC AutoAI: Run Summary")
            print("=" * 42)
            print(f"Processed: {done} ({'dry run saved' if dry_run else 'applied'})")
            if not dry_run:
                print(f"To finish: {handed_off} (extra questions — see Needs Portal)")
            print(f"Failed:    {failed}")
            if skipped:
                print("Skipped:   " + ", ".join(f"{k} {v}" for k, v in sorted(skipped.items(), key=lambda kv: -kv[1])))
            print("Saved to:  data/applications.db")
            print("=" * 42)

            if not dry_run and done > 0:
                send_auto_digest_if_enabled("YC AutoAI")

            return {"ok": True, "dry_run": dry_run, "applied": done, "failed": failed,
                    "handed_off": handed_off, "jobs": results}
        except Exception as e:
            print(f"❌ YC AutoAI Error: {e}")
            return {"ok": False, "error": str(e), "applied": done, "failed": failed}

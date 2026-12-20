"""Picks up to ``BATCH_SIZE`` quick-apply jobs from the visible Naukri tab.

Jobs that can't be quick-applied (company-site, walk-in, no checkbox) are saved
to the tracker as "needs portal action" instead of being silently skipped.
"""

import random
import re

from playwright.async_api import Page

from app.core.human import human_delay
from app.database.applications_db import normalize_job_url
from app.platforms.naukri.report import record_failed_jobs

BATCH_SIZE = 5  # Naukri's bulk-apply limit

_REVIEW_COUNT_PATTERN = re.compile(r"^[\d,]+\s*Reviews?$", re.IGNORECASE)
_EXP_RANGE_PATTERN = re.compile(r"(\d+)\s*-\s*(\d+)\s*Yrs?", re.IGNORECASE)
_EXP_SINGLE_PATTERN = re.compile(r"\b(\d+)\s*Yrs?\b", re.IGNORECASE)
_FRESHER_PATTERN = re.compile(r"\bfresher\b", re.IGNORECASE)

_seen_job_keys: set[str] = set()


def _job_key(job_info: dict) -> str:
    if job_info.get("job_id"):
        return job_info["job_id"]
    if job_info.get("url"):
        return job_info["url"]
    return f"{job_info.get('title', '')}|{job_info.get('company', '')}"


async def _get_min_experience_required(article) -> int | None:
    text = ""
    try:
        exp_el = article.locator('.experience').first
        if await exp_el.count() > 0:
            text = (await exp_el.inner_text()).strip()
    except Exception:
        text = ""

    if not text:
        try:
            text = await article.inner_text()
        except Exception:
            return None

    if _FRESHER_PATTERN.search(text):
        return 0

    range_match = _EXP_RANGE_PATTERN.search(text)
    if range_match:
        return int(range_match.group(1))

    single_match = _EXP_SINGLE_PATTERN.search(text)
    if single_match:
        return int(single_match.group(1))

    return None


async def _extract_job_info(article) -> dict:
    async def safe_text(selectors: list[str], reject: re.Pattern | None = None) -> str:
        for selector in selectors:
            try:
                locator = article.locator(selector)
                count = await locator.count()
                for idx in range(count):
                    raw = (await locator.nth(idx).inner_text()).strip()
                    if not raw:
                        continue
                    candidate = raw.splitlines()[0].strip() or raw
                    if candidate and not (reject and reject.match(candidate)):
                        return candidate
            except Exception:
                continue
        return "Unknown"

    async def safe_href(selectors: list[str]) -> str:
        for selector in selectors:
            try:
                locator = article.locator(selector)
                count = await locator.count()
                for idx in range(count):
                    href = await locator.nth(idx).get_attribute("href")
                    if href and "ambitionbox.com" not in href:
                        return href
            except Exception:
                continue
        return ""

    title_selectors = ['a.jt-title-link', 'a[data-tuple-title="true"]', 'a.title', '.title a', '.title', 'h2 a', 'h3 a']
    company_selectors = ['.companyInfo button.subTitle', '.companyWrapper button', 'a.comp-name', '.comp-name', '.companyInfo a', '.subTitle']

    job_id = ""
    try:
        job_id = (await article.get_attribute("data-job-id")) or ""
    except Exception:
        pass

    return {
        "job_id": job_id,
        "title": await safe_text(title_selectors),
        "company": await safe_text(company_selectors, reject=_REVIEW_COUNT_PATTERN),
        "url": normalize_job_url(await safe_href(title_selectors + ['a[href*="job-listings"]', 'a'])),
    }


async def _is_walkin(article) -> bool:
    try:
        return await article.get_by_text("Walk-in", exact=False).count() > 0
    except Exception:
        return False


async def select_jobs(
    page: Page,
    job_meta_by_id: dict[str, dict] | None = None,
    max_experience_years: int = 3,
) -> list[dict]:
    card_selectors = [
        'article.jobTuple',
        '.srp-jobtuple-wrapper',
        '.cust-job-tuple',
    ]
    articles = None
    article_count = 0
    for sel in card_selectors:
        loc = page.locator(sel)
        cnt = await loc.count()
        if cnt > 0:
            articles = loc
            article_count = cnt
            print(f"🔍 Naukri AutoAI: Matched {cnt} job cards using '{sel}'.")
            break

    if not articles or article_count == 0:
        print("🔍 Naukri AutoAI: Found 0 job cards with all known selectors.")
        return []

    meta_map = job_meta_by_id or {}
    selected_jobs = []
    skipped_exp = 0
    skipped_walkin = 0
    saved_portal = 0
    skipped_seen = 0
    for i in range(article_count):
        if len(selected_jobs) >= BATCH_SIZE:
            break
        article = articles.nth(i)

        cb_label = article.locator('label.tuple-check-box').first
        cb_input = article.locator('input.tuple-check-input, input[type="checkbox"]').first
        has_checkbox = (await cb_label.count() > 0) or (await cb_input.count() > 0)

        job_id = ""
        try:
            job_id = ((await article.get_attribute("data-job-id")) or "").strip()
        except Exception:
            pass
        meta = meta_map.get(job_id) or {}

        is_company_site = bool(meta.get("companyApplyJob"))
        is_walkin_meta = bool(meta.get("walkinJob"))
        is_multi_disabled = meta.get("showMultipleApply") is False

        # Capture company-site / external-portal / walk-in listings instead of silently skipping them
        if is_company_site or is_walkin_meta or not has_checkbox or is_multi_disabled:
            job_info = await _extract_job_info(article)
            key = _job_key(job_info)
            if key in _seen_job_keys:
                continue

            min_exp = meta.get("minimumExperience")
            if min_exp is None:
                min_exp = await _get_min_experience_required(article)
            if min_exp is not None and int(min_exp) > max_experience_years:
                skipped_exp += 1
                _seen_job_keys.add(key)
                continue

            _seen_job_keys.add(key)
            if is_walkin_meta or await _is_walkin(article):
                skipped_walkin += 1
                record_failed_jobs([job_info], "Walk-in listing (not supported by quick apply)")
                print(f"📝 Naukri AutoAI: Saved Walk-in listing to dashboard: {job_info['title']} @ {job_info['company']}")
            else:
                saved_portal += 1
                reason = (
                    "Apply on company website (external portal)"
                    if is_company_site
                    else "Apply on company website (no quick-apply checkbox)"
                )
                record_failed_jobs([job_info], reason)
                print(f"🌐 Naukri AutoAI: Saved company-site job to dashboard: {job_info['title']} @ {job_info['company']}")
            continue

        # Check if already selected
        is_checked = await article.locator('.naukicon-ot-Checked').count() > 0
        if not is_checked and await cb_input.count() > 0:
            try:
                is_checked = await cb_input.is_checked()
            except Exception:
                pass
        if is_checked:
            continue

        if await _is_walkin(article):
            skipped_walkin += 1
            walkin_info = await _extract_job_info(article)
            wkey = _job_key(walkin_info)
            if wkey not in _seen_job_keys:
                _seen_job_keys.add(wkey)
                record_failed_jobs([walkin_info], "Walk-in listing (not supported by quick apply)")
            print(f"⏭️ Naukri AutoAI: Skipping Walk-in listing (saved to dashboard): {walkin_info['title']} @ {walkin_info['company']}")
            continue

        min_experience = await _get_min_experience_required(article)
        if min_experience is not None and min_experience > max_experience_years:
            skipped_exp += 1
            print(f"⏭️ Naukri AutoAI: Skipping job requiring {min_experience}+ yrs experience (limit is {max_experience_years} yrs).")
            continue

        job_info = await _extract_job_info(article)
        key = _job_key(job_info)
        if key in _seen_job_keys:
            skipped_seen += 1
            print(f"⏭️ Naukri AutoAI: Already attempted this run, skipping: {job_info['title']} @ {job_info['company']}")
            continue

        # Random scroll simulation
        if random.random() > 0.6:
            await page.mouse.wheel(0, random.randint(200, 400))

        # Click the visible label (verified against live DOM to check input & enable Apply button)
        clicked_ok = False
        try:
            target = cb_label if await cb_label.count() > 0 else cb_input
            await target.scroll_into_view_if_needed(timeout=5000)
            await target.click(timeout=5000)
            if await cb_input.count() > 0:
                clicked_ok = await cb_input.is_checked()
            else:
                clicked_ok = await article.locator('.naukicon-ot-Checked').count() > 0
        except Exception as e:
            print(f"⚠️ Naukri AutoAI: Label click failed for {job_info['title']}: {e}")

        if not clicked_ok and await cb_input.count() > 0:
            try:
                await cb_input.check(force=True, timeout=5000)
                clicked_ok = await cb_input.is_checked()
            except Exception as e:
                print(f"⚠️ Naukri AutoAI: Fallback checkbox check failed for {job_info['title']}: {e}")

        if not clicked_ok:
            print(f"⚠️ Naukri AutoAI: Could not select checkbox for: {job_info['title']} @ {job_info['company']}")
            continue

        _seen_job_keys.add(key)
        selected_jobs.append(job_info)
        print(f"✅ Selected job {len(selected_jobs)}/{BATCH_SIZE}: {job_info['title']} @ {job_info['company']}")
        await human_delay(1.5, 3.0)

    print(
        f"📊 Naukri AutoAI: Tab summary — selected={len(selected_jobs)}, "
        f"saved_portal={saved_portal}, skipped_walkin={skipped_walkin}, "
        f"skipped_exp={skipped_exp}, skipped_seen={skipped_seen}"
    )
    return selected_jobs

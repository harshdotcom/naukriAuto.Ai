import os
import random
from typing import Any

from dotenv import load_dotenv
from playwright.async_api import async_playwright

from app.database.applications_db import has_applied_job, init_db, record_failed_job, upsert_job
from app.instahyre.login import OPPORTUNITIES_URL, handle_instahyre_login
from app.instahyre.scraper import extract_api_metadata, find_opportunity_modal, scrape_modal_job
from app.utils.email_digest import get_email_config, send_daily_digest
from app.utils.human import human_delay

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def _close_modal_if_open(page) -> None:
    for sel in [
        '.candidate-apply-modal i.fa-close',
        '.application-modal-wrap i.fa-close',
        '.application-modal-block .close',
        'button[aria-label="Close"]',
    ]:
        btn = page.locator(sel).first
        try:
            if await btn.count() > 0 and await btn.is_visible(timeout=400):
                await btn.click()
                await human_delay(0.5, 0.9)
                return
        except Exception:
            continue
    try:
        await page.keyboard.press("Escape")
        await human_delay(0.3, 0.6)
    except Exception:
        pass


async def _click_apply_in_modal(page, modal) -> bool:
    """Click the exact Apply button inside Instahyre's verified .candidate-apply-modal DOM."""
    # Exact verified DOM: <div class="apply" ng-click="submitChoice(opp, true)"><button class="btn btn-lg btn-primary new-btn">Apply</button></div>
    apply_selectors = [
        'div.apply button.btn-primary.new-btn',
        'div.apply button',
        'div.row.bar-actions div.apply',
        'button.btn-primary.new-btn:has-text("Apply")',
        'button:has-text("Apply"):not(:has-text("Applied"))',
    ]
    before_title = ""
    try:
        h1 = modal.locator("h1").first
        if await h1.count() > 0:
            before_title = (await h1.inner_text()).strip()
    except Exception:
        pass

    for sel in apply_selectors:
        btn = modal.locator(sel).first
        try:
            if await btn.count() == 0:
                continue
            box = await btn.bounding_box()
            if not box or box["width"] < 10 or box["height"] < 10:
                continue
            if not await btn.is_enabled():
                continue
            label = (await btn.inner_text()).strip().lower()
            if label and label not in ("apply", "apply now", "quick apply", "apply to job"):
                continue

            await btn.scroll_into_view_if_needed(timeout=4000)
            await btn.click(timeout=6000)
            await human_delay(1.8, 2.8)

            # Confirm any follow-up modal if Instahyre asks
            confirm = page.locator(
                '.application-modal-wrap button:has-text("Confirm"), '
                '.application-modal-wrap button:has-text("Submit"), '
                '.application-modal-wrap button:has-text("Yes, apply")'
            ).first
            try:
                if await confirm.count() > 0 and await confirm.is_visible(timeout=800):
                    await confirm.click()
                    await human_delay(1.0, 1.8)
            except Exception:
                pass

            # Wait briefly to see if modal closed or auto-advanced to next opportunity
            for _ in range(6):
                await page.wait_for_timeout(400)
                cur_modal = await find_opportunity_modal(page)
                if not cur_modal:
                    return True
                try:
                    cur_h1 = cur_modal.locator("h1").first
                    cur_title = (await cur_h1.inner_text()).strip() if await cur_h1.count() > 0 else ""
                    if before_title and cur_title and cur_title != before_title:
                        return True
                except Exception:
                    return True
            return True
        except Exception as e:
            print(f"⚠️ Instahyre AutoAI: Selector '{sel}' click attempt failed: {e}")
            continue

    return False


async def run_instahyre_bot(max_applications: int | None = None, dry_run: bool = False) -> dict[str, Any]:
    load_dotenv(os.path.join(BASE_DIR, ".env"), override=True)
    init_db()

    if max_applications is None:
        raw_cap = os.getenv("INSTAHYRE_MAX_APPS", "50").strip()
        try:
            max_applications = int(raw_cap) if raw_cap else 50
        except ValueError:
            max_applications = 50

    applied_count = 0
    seen_keys: set[str] = set()
    scraped_jobs: list[dict[str, Any]] = []
    failed_count = 0
    api_meta_map: dict[str, dict[str, Any]] = {}

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,
            slow_mo=random.randint(35, 65),
        )
        context = await browser.new_context(
            viewport={"width": 1366, "height": 840},
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        )
        page = await context.new_page()

        async def _capture_api(resp):
            url = resp.url.lower()
            if resp.status == 200 and any(k in url for k in ("job_search", "candidate_opportunity", "opportunities", "/api/v1/")):
                ctype = (resp.headers.get("content-type") or "").lower()
                if "json" not in ctype:
                    return
                try:
                    payload = await resp.json()
                    extracted = extract_api_metadata(payload)
                    if extracted:
                        api_meta_map.update(extracted)
                except Exception:
                    pass

        page.on("response", _capture_api)

        try:
            logged_in = await handle_instahyre_login(page)
            if not logged_in:
                return {"ok": False, "error": "Login failed or timed out.", "applied": 0, "failed": 0}

            await page.goto(OPPORTUNITIES_URL, wait_until="domcontentloaded", timeout=60000)
            await human_delay(3, 5)
            print(f"🌐 Instahyre AutoAI: Scanning opportunities (dry_run={dry_run}, cap={max_applications})...")

            seen_card_texts: set[str] = set()
            no_new_rounds = 0
            while applied_count < max_applications and no_new_rounds < 3:
                modal = await find_opportunity_modal(page)
                if not modal:
                    # Exact verified card link selector on Instahyre: a#employer-profile-opportunity (ng-click="openApplyModal(opp)")
                    view_buttons = page.locator(
                        'a#employer-profile-opportunity, button:has-text("View"), a:has-text("View job")'
                    )
                    btn_count = await view_buttons.count()
                    if btn_count == 0:
                        no_new_rounds += 1
                        print("ℹ️ Instahyre AutoAI: No more visible opportunities found.")
                        await human_delay(1.5, 2.5)
                        continue

                    opened = False
                    for idx in range(min(btn_count, 50)):
                        vb = view_buttons.nth(idx)
                        try:
                            box = await vb.bounding_box()
                            if not box or box["width"] < 10 or box["height"] < 10:
                                continue
                            card_sig = " ".join((await vb.inner_text()).split())[:140].lower()
                            if card_sig and card_sig in seen_card_texts:
                                continue
                            await vb.scroll_into_view_if_needed(timeout=3000)
                            await vb.click(timeout=5000)
                            if card_sig:
                                seen_card_texts.add(card_sig)
                            await human_delay(1.5, 2.5)
                            modal = await find_opportunity_modal(page)
                            if modal:
                                opened = True
                                break
                        except Exception:
                            continue

                    if not opened or not modal:
                        no_new_rounds += 1
                        print("ℹ️ Instahyre AutoAI: No more unseen opportunity modals to open.")
                        continue

                job_info = await scrape_modal_job(page, modal, api_meta_map=api_meta_map)
                key = f"{job_info['company'].lower()}|{job_info['title'].lower()}"
                if key in seen_keys:
                    no_new_rounds += 1
                    print(f"⏭️ Instahyre AutoAI: Already processed in this run: {job_info['title']} @ {job_info['company']}")
                    await _close_modal_if_open(page)
                    continue

                seen_keys.add(key)
                no_new_rounds = 0

                rec_log = f" | Recruiter: {job_info['recruiter_name']}" if job_info["recruiter_name"] else ""
                print(
                    f"📄 Instahyre AutoAI: Found '{job_info['title']}' @ '{job_info['company']}'"
                    f"{rec_log} | Match: {job_info['match_score'] or 'N/A'}"
                )

                if has_applied_job(job_info, platform="instahyre"):
                    print(f"⏭️ Instahyre AutoAI: Already applied in DB, skipping: {job_info['company']}")
                    await _close_modal_if_open(page)
                    continue

                if dry_run:
                    scraped_jobs.append(job_info)
                    upsert_job(
                        job_info,
                        status="external_portal",
                        reason="Saved from Instahyre dry run (review & apply)",
                        source="bot",
                        platform="instahyre",
                    )
                    applied_count += 1
                    print(f"📝 Instahyre AutoAI [DRY RUN]: Saved {applied_count}/{max_applications} to dashboard.")
                    await _close_modal_if_open(page)
                    continue

                clicked = await _click_apply_in_modal(page, modal)
                if clicked:
                    upsert_job(job_info, status="applied", source="bot", platform="instahyre")
                    scraped_jobs.append(job_info)
                    applied_count += 1
                    print(f"✅ Instahyre AutoAI: Applied ({applied_count}/{max_applications}): {job_info['title']} @ {job_info['company']}")
                    await human_delay(2.0, 3.8)
                    # Instahyre often auto-advances to the next modal; if it closed, loop re-opens next card.
                else:
                    failed_count += 1
                    record_failed_job(
                        job_info,
                        reason="Could not click Apply button in Instahyre modal",
                        platform="instahyre",
                    )
                    print(f"⚠️ Instahyre AutoAI: Apply button unavailable for {job_info['title']} @ {job_info['company']}")
                    await _close_modal_if_open(page)

            print("\n📋 Instahyre AutoAI: Run Summary")
            print("=" * 42)
            print(f"Processed: {applied_count} ({'dry run saved' if dry_run else 'applied'})")
            print(f"Failed:    {failed_count}")
            print("Saved to:  data/applications.db")
            print("=" * 42)

            if not dry_run and applied_count > 0:
                email_cfg = get_email_config()
                if email_cfg.get("send_auto"):
                    res = send_daily_digest()
                    if res.get("ok"):
                        print(f"📧 Instahyre AutoAI: Daily digest sent to {res.get('recipient')}.")
                    else:
                        print(f"⚠️ Instahyre AutoAI: Email digest failed: {res.get('error')}")

            return {
                "ok": True,
                "dry_run": dry_run,
                "applied": applied_count,
                "failed": failed_count,
                "jobs": scraped_jobs,
            }

        except Exception as e:
            print(f"❌ Instahyre AutoAI Error: {e}")
            return {"ok": False, "error": str(e), "applied": applied_count, "failed": failed_count}
        finally:
            await browser.close()

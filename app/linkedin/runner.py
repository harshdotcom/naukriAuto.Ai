from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from playwright.async_api import async_playwright

from app.ai.llm import init_llm
from app.database.applications_db import has_tracked_job, init_db, record_failed_job, upsert_job
from app.linkedin.click_buttons import close_modal
from app.linkedin.click_easy_apply import capture_external_apply_url, click_easy_apply, inspect_apply_button
from app.linkedin.config import SESSION_DIR, get_linkedin_config
from app.linkedin.connect_hiring_team import (
    extract_hiring_team_members,
    get_current_job_context,
    send_connection_requests,
)
from app.linkedin.daily_limit import DailySubmissionLimitReached, stop_if_daily_submission_limit_visible
from app.linkedin.excluded_job import is_excluded_job
from app.linkedin.fill_form import fill_easy_apply_form
from app.linkedin.login import handle_linkedin_login
from app.linkedin.safety import (
    SecurityCheckpointDetected,
    check_for_security_checkpoint,
    get_linkedin_easy_applied_today,
    maybe_take_batch_break,
    natural_read_job,
    random_pause,
)
from app.utils.email_digest import get_email_config, send_daily_digest
from app.utils.human import human_delay


def _build_search_url(base_url: str, start: int, easy_only: bool = False) -> str:
    parsed = urlparse(base_url)
    query = parse_qs(parsed.query)
    if easy_only:
        query["f_AL"] = ["true"]
    else:
        # Remove Easy-Apply-only filter so search returns a mix of Easy Apply + company-site jobs
        query.pop("f_AL", None)
    query["start"] = [str(start)]
    return urlunparse(parsed._replace(query=urlencode(query, doseq=True)))


async def run_linkedin_bot(
    max_applications: int | None = None,
    dry_run: bool = False,
    easy_only: bool = False,
) -> dict:
    cfg = get_linkedin_config()
    if not cfg["job_link"]:
        print("❌ LinkedIn AutoAI: LINKEDIN_JOB_LINK is missing in .env.")
        return {"ok": False, "error": "LINKEDIN_JOB_LINK missing in .env", "applied": 0, "curated": 0, "failed": 0}

    init_db()
    cap = max_applications if max_applications is not None else cfg["max_apps"]
    daily_easy_limit = cfg["daily_easy_limit"]
    already_easy_today = get_linkedin_easy_applied_today()
    llm = init_llm() if not dry_run else None

    easy_applied_count = 0
    curated_external_count = 0
    failed_count = 0
    seen_job_ids: set[str] = set()
    start = 0

    def total_processed() -> int:
        return easy_applied_count + curated_external_count

    def easy_limit_reached() -> bool:
        return (already_easy_today + easy_applied_count) >= daily_easy_limit

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            user_data_dir=SESSION_DIR,
            headless=False,
            viewport={"width": 1366, "height": 840},
        )
        page = context.pages[0] if context.pages else await context.new_page()

        try:
            logged_in = await handle_linkedin_login(page, cfg["email"], cfg["password"])
            if not logged_in:
                return {"ok": False, "error": "LinkedIn login failed or timed out.", "applied": 0, "curated": 0, "failed": 0}

            mode_label = "Easy Apply only" if easy_only else "Mixed (Easy Apply + curate company-site jobs)"
            print(
                f"🌐 LinkedIn AutoAI: Mode={mode_label} | dry_run={dry_run} | total_cap={cap} | "
                f"daily_easy_limit={daily_easy_limit} ({already_easy_today} already applied today)"
            )

            empty_pages = 0
            while total_processed() < cap and empty_pages < 2:
                page_url = _build_search_url(cfg["job_link"], start, easy_only=easy_only)
                print(f"🔎 LinkedIn AutoAI: Opening {page_url}")
                await page.goto(page_url, wait_until="domcontentloaded", timeout=60000)
                await random_pause(3.5, 6.0)
                await check_for_security_checkpoint(page)
                await stop_if_daily_submission_limit_visible(page)

                JOB_CARD_SELECTOR = "div[role='button'][componentkey^='job-card-component-ref-'], .job-card-container"
                try:
                    await page.wait_for_selector(JOB_CARD_SELECTOR, timeout=10000)
                    is_search_page = True
                except Exception:
                    is_search_page = False

                if not is_search_page:
                    empty_pages += 1
                    print("ℹ️ LinkedIn AutoAI: No job cards found on this page.")
                    start += 25
                    continue

                empty_pages = 0
                cards = page.locator(JOB_CARD_SELECTOR)
                count = await cards.count()
                print(f"📋 LinkedIn AutoAI: Found {count} job cards on page (start={start}).")

                for i in range(count):
                    if total_processed() >= cap:
                        break
                    try:
                        cards = page.locator(JOB_CARD_SELECTOR)
                        card = cards.nth(i)
                        if await card.count() == 0:
                            continue

                        await card.scroll_into_view_if_needed(timeout=4000)
                        await human_delay(0.7, 1.3)

                        # Detect already-applied / already-in-progress badge without false-matching "clicked apply"
                        card_text = " ".join((await card.inner_text()).split())
                        card_text_low = card_text.lower()
                        if (
                            await card.locator("li:text-is('Applied')").count() > 0
                            or " · applied" in card_text_low
                            or "in progress" in card_text_low
                        ):
                            print(f"⏭️ LinkedIn AutoAI: Job {i + 1} already applied/in-progress on LinkedIn.")
                            continue

                        ck = (await card.get_attribute("componentkey")) or ""
                        # Pre-skip already tracked job IDs from DB before even clicking
                        if ck.startswith("job-card-component-ref-"):
                            cid_pre = ck.replace("job-card-component-ref-", "").strip()
                            if cid_pre.isdigit() and has_tracked_job({"job_id": cid_pre}, platform="linkedin"):
                                print(f"⏭️ LinkedIn AutoAI: Already tracked in DB (id={cid_pre}), skipping.")
                                continue
                        await card.click(timeout=6000)
                        await natural_read_job(page)
                        await check_for_security_checkpoint(page)
                        await stop_if_daily_submission_limit_visible(page)

                        job_info = await get_current_job_context(page)
                        if not job_info.get("job_id") and ck.startswith("job-card-component-ref-"):
                            cid = ck.replace("job-card-component-ref-", "").strip()
                            if cid.isdigit():
                                job_info["job_id"] = cid
                                job_info["url"] = f"https://www.linkedin.com/jobs/view/{cid}"
                        if job_info["company"] == "Unknown":
                            raw_lines = [ln.strip() for ln in (await card.inner_text()).splitlines() if ln.strip()]
                            # Card format typically: [title, title_dup?, company, location, ...]
                            for ln in raw_lines:
                                if (
                                    ln.lower() != job_info["title"].lower()
                                    and not ln.lower().startswith("selected,")
                                    and "verified job" not in ln.lower()
                                    and "posted " not in ln.lower()
                                    and "applicant" not in ln.lower()
                                    and "alumni" not in ln.lower()
                                    and "connection" not in ln.lower()
                                    and "promoted" not in ln.lower()
                                ):
                                    job_info["company"] = ln
                                    break
                        job_info["platform"] = "linkedin"
                        dedup_key = job_info.get("job_id") or f"{job_info['company'].lower()}|{job_info['title'].lower()}"
                        if dedup_key in seen_job_ids:
                            continue
                        seen_job_ids.add(dedup_key)

                        if is_excluded_job(job_info["title"], job_info["company"]):
                            continue

                        if has_tracked_job(job_info, platform="linkedin"):
                            print(f"⏭️ LinkedIn AutoAI: Already tracked in DB, skipping: {job_info['title']} @ {job_info['company']}")
                            continue

                        members = await extract_hiring_team_members(page)
                        if members:
                            job_info["hiring_team"] = members
                            job_info["recruiter_name"] = members[0]["name"]
                            job_info["recruiter_linkedin"] = members[0]["profile_url"]
                            job_info["recruiter_role"] = members[0].get("role") or "Hiring Team"
                            print(
                                f"👥 LinkedIn AutoAI: Saved {len(members)} referral/hiring contact(s): "
                                + ", ".join(m["name"] for m in members[:4])
                            )

                        apply_mode, direct_href = await inspect_apply_button(page)
                        if apply_mode == "already_applied":
                            print(f"⏭️ LinkedIn AutoAI: Already applied: {job_info['title']} @ {job_info['company']}")
                            continue

                        if apply_mode == "external":
                            if easy_only:
                                continue
                            # In live mode, click Apply so LinkedIn moves the job to "In progress -> Clicked apply"
                            ext_url = (
                                direct_href
                                if dry_run
                                else await capture_external_apply_url(page, direct_href, trigger_click=True)
                            )
                            upsert_job(
                                job_info,
                                status="external_portal",
                                reason="Apply on company website (LinkedIn external apply)",
                                source="bot",
                                external_url=ext_url,
                                platform="linkedin",
                            )
                            curated_external_count += 1
                            ext_note = f" | Portal: {ext_url}" if ext_url else " | Open LinkedIn link to apply"
                            clicked_tag = " [marked Clicked apply]" if not dry_run else ""
                            print(
                                f"🌐 LinkedIn AutoAI: Curated company-site ({total_processed()}/{cap}){clicked_tag}: "
                                f"{job_info['title']} @ {job_info['company']}{ext_note}"
                            )
                            await maybe_take_batch_break(total_processed(), every_n=10)
                            await random_pause(3.0, 6.5)
                            continue

                        if apply_mode == "missing":
                            print(f"⚠️ LinkedIn AutoAI: No Apply button found for {job_info['title']} @ {job_info['company']}.")
                            continue

                        # Respect daily Easy Apply safety cap: save extras to dashboard instead of risking account limits
                        if not dry_run and easy_limit_reached():
                            upsert_job(
                                job_info,
                                status="external_portal",
                                reason=f"Saved for tomorrow (daily Easy Apply safety cap of {daily_easy_limit} reached)",
                                source="bot",
                                platform="linkedin",
                            )
                            curated_external_count += 1
                            print(
                                f"🛡️ LinkedIn AutoAI: Daily Easy Apply cap ({daily_easy_limit}) reached — "
                                f"saved ({total_processed()}/{cap}) to dashboard instead: {job_info['title']} @ {job_info['company']}"
                            )
                            await maybe_take_batch_break(total_processed(), every_n=10)
                            continue

                        # apply_mode == "easy_apply"
                        if dry_run:
                            upsert_job(
                                job_info,
                                status="external_portal",
                                reason="Saved from LinkedIn dry run (Easy Apply)",
                                source="bot",
                                platform="linkedin",
                            )
                            easy_applied_count += 1
                            print(
                                f"📝 LinkedIn AutoAI [DRY RUN]: Saved Easy Apply ({total_processed()}/{cap}): "
                                f"{job_info['title']} @ {job_info['company']}"
                            )
                            continue

                        opened = await click_easy_apply(page)
                        if not opened:
                            record_failed_job(
                                job_info,
                                reason="Apply on company website (LinkedIn external apply)",
                                platform="linkedin",
                            )
                            curated_external_count += 1
                            continue

                        submitted = await fill_easy_apply_form(
                            page,
                            llm,
                            phone_number=cfg["phone_number"],
                            default_location=cfg["default_location"],
                        )
                        await human_delay(1.5, 2.5)
                        await close_modal(page)

                        if submitted:
                            if cfg["auto_connect"] and members:
                                res_list = await send_connection_requests(
                                    page,
                                    members,
                                    job_info["title"],
                                    job_info["company"],
                                    cfg["connection_note_template"],
                                )
                                summary = ", ".join(f"{r['name']}: {r['status']}" for r in res_list)
                                job_info["notes"] = f"Hiring team outreach — {summary}"

                            upsert_job(job_info, status="applied", source="bot", platform="linkedin")
                            easy_applied_count += 1
                            print(
                                f"✅ LinkedIn AutoAI: Easy Applied ({total_processed()}/{cap}, "
                                f"today easy={already_easy_today + easy_applied_count}/{daily_easy_limit}): "
                                f"{job_info['title']} @ {job_info['company']}"
                            )
                            await maybe_take_batch_break(total_processed(), every_n=10)
                            await random_pause(12, 24, label="Pacing before next job")
                        else:
                            failed_count += 1
                            record_failed_job(
                                job_info,
                                reason="Easy Apply form did not complete submission",
                                platform="linkedin",
                            )
                    except SecurityCheckpointDetected as e:
                        print(f"🛑 LinkedIn AutoAI: {e}")
                        return {
                            "ok": True,
                            "checkpoint_detected": True,
                            "applied": easy_applied_count,
                            "curated": curated_external_count,
                            "total": total_processed(),
                            "failed": failed_count,
                        }
                    except DailySubmissionLimitReached as e:
                        print(f"🛑 LinkedIn AutoAI: {e}")
                        return {
                            "ok": True,
                            "limit_reached": True,
                            "applied": easy_applied_count,
                            "curated": curated_external_count,
                            "total": total_processed(),
                            "failed": failed_count,
                        }
                    except Exception as e:
                        failed_count += 1
                        print(f"⚠️ LinkedIn AutoAI: Error on job {i + 1}: {e}")

                start += 25
                if total_processed() < cap:
                    await random_pause(8, 15, label="Moving to next results page")

            print("\n📋 LinkedIn AutoAI: Run Summary")
            print("=" * 48)
            print(f"Easy Applied:             {easy_applied_count}{' (dry run saved)' if dry_run else ''}")
            print(f"Curated (Company Site):   {curated_external_count}")
            print(f"Total Processed:          {total_processed()} / {cap}")
            print(f"Failed:                   {failed_count}")
            print("Saved to:                 data/applications.db")
            print("=" * 48)

            if not dry_run and total_processed() > 0:
                email_cfg = get_email_config()
                if email_cfg.get("send_auto"):
                    res = send_daily_digest()
                    if res.get("ok"):
                        print(f"📧 LinkedIn AutoAI: Daily digest sent to {res.get('recipient')}.")
                    else:
                        print(f"⚠️ LinkedIn AutoAI: Email digest failed: {res.get('error')}")

            return {
                "ok": True,
                "dry_run": dry_run,
                "applied": easy_applied_count,
                "curated": curated_external_count,
                "total": total_processed(),
                "failed": failed_count,
            }
        except SecurityCheckpointDetected as e:
            print(f"🛑 LinkedIn AutoAI: {e}")
            return {
                "ok": True,
                "checkpoint_detected": True,
                "applied": easy_applied_count,
                "curated": curated_external_count,
                "total": total_processed(),
                "failed": failed_count,
            }
        except DailySubmissionLimitReached as e:
            print(f"🛑 LinkedIn AutoAI: {e}")
            return {
                "ok": True,
                "limit_reached": True,
                "applied": easy_applied_count,
                "curated": curated_external_count,
                "total": total_processed(),
                "failed": failed_count,
            }
        finally:
            await context.close()

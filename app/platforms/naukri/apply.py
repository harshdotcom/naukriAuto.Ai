"""Clicks Naukri's bulk Apply for the selected batch and handles the outcome."""

import re
from typing import Any

from playwright.async_api import Page

from app.core.human import human_delay
from app.platforms.naukri.questionnaire import answer_questionnaire
from app.platforms.naukri.report import record_applied_jobs, record_failed_jobs

ERROR_TOAST_PATTERN = re.compile(r"error processing your request", re.IGNORECASE)

async def apply_to_selected(
    page: Page,
    llm: Any,
    resume: str,
    system_prompt: str,
    human_prompt: str,
    selected_jobs: list[dict] | None = None,
) -> bool:
    print(f"🤖 Naukri AutoAI: Applying to batch ({len(selected_jobs or [])} job(s))...")
    apply_btn = page.locator('button.multi-apply-button').first
    if await apply_btn.count() == 0:
        apply_btn = page.get_by_role("button", name=re.compile(r"^Apply", re.IGNORECASE)).first
    if await apply_btn.count() == 0:
        print("⚠️ Naukri AutoAI: Apply button not found.")
        return False

    if not await apply_btn.is_enabled():
        print("⚠️ Naukri AutoAI: Apply button is disabled — no jobs appear selected. Skipping batch.")
        return False

    context = page.context
    opened_tabs = []
    def _on_new_page(new_page):
        opened_tabs.append(new_page)
    context.on("page", _on_new_page)

    await apply_btn.scroll_into_view_if_needed(timeout=5000)
    await apply_btn.click(timeout=10000)
    await human_delay(1.5, 2.5)

    context.remove_listener("page", _on_new_page)
    external_url = ""
    for tab in opened_tabs:
        try:
            if not external_url:
                try:
                    await tab.wait_for_load_state("domcontentloaded", timeout=4000)
                except Exception:
                    pass
                candidate_url = (tab.url or "").strip()
                if candidate_url and candidate_url != "about:blank" and "naukri.com" not in candidate_url:
                    external_url = candidate_url
            await tab.close()
        except Exception:
            pass

    redirected_externally = bool(opened_tabs) or "naukri.com" not in page.url
    if not external_url and "naukri.com" not in page.url and page.url != "about:blank":
        external_url = page.url

    error_toast = page.get_by_text(ERROR_TOAST_PATTERN)
    has_error_toast = await error_toast.count() > 0

    if redirected_externally or has_error_toast:
        reason = (
            "Apply redirects to an external company career portal (not supported by quick apply)"
            if redirected_externally else
            "Naukri error processing the apply request"
        )
        print(f"⚠️ Naukri AutoAI: Skipping this batch — {reason}. Moving to next batch.")
        if selected_jobs:
            record_failed_jobs(selected_jobs, reason, external_url=external_url)
        if "naukri.com" not in page.url:
            try:
                await page.go_back(timeout=5000)
            except Exception:
                pass
        try:
            await page.locator('[class*="close" i], [class*="cross" i]').first.click(timeout=2000)
        except Exception:
            pass
        return False

    await answer_questionnaire(page, llm, resume, system_prompt, human_prompt)
    if selected_jobs:
        record_applied_jobs(selected_jobs)
    print("🎉 Naukri AutoAI: Batch Operation Successful. Taking a short break before next batch.")
    await human_delay(1, 5)
    return True

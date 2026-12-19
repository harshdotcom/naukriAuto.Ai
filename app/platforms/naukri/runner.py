"""Naukri bot orchestration: login → loop over recommendation tabs → select a
batch of jobs → bulk apply → answer the questionnaire → repeat until the cap is
hit or no eligible jobs remain."""

import random
from typing import Any

from playwright.async_api import async_playwright

from app.ai.llm import init_llm
from app.core import settings
from app.core.human import human_delay
from app.platforms.naukri.apply import apply_to_selected
from app.platforms.naukri.job_page import RECOMMENDATION_TABS, open_recommended_jobs, open_tab
from app.platforms.naukri.login import login
from app.platforms.naukri.report import save_and_print_report
from app.platforms.naukri.select_jobs import select_jobs
from app.services.profile import get_human_prompt, get_resume, get_system_prompt

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)


async def run_naukri_bot(max_applications: int | None = None) -> dict[str, Any]:
    settings.reload()
    llm = init_llm()
    resume = get_resume()
    if llm is None:
        return {"ok": False, "error": "AI engine failed to start (check the Groq API key)."}
    if not resume.strip():
        return {"ok": False, "error": "Resume is empty (Settings → Profile)."}

    cap = max_applications or settings.get_int("NAUKRI_MAX_APPS")
    max_exp = settings.get_int("NAUKRI_MAX_EXPERIENCE_YEARS")
    system_prompt, human_prompt = get_system_prompt(), get_human_prompt()
    total_applied = 0

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False, slow_mo=random.randint(40, 80))
        context = await browser.new_context(viewport={"width": 1280, "height": 720}, user_agent=USER_AGENT)
        page = await context.new_page()

        # Naukri's recom-jobs API tells us which jobs are company-site / walk-in, which
        # have no quick-apply checkbox; capture it so those still reach the dashboard.
        job_meta_by_id: dict[str, dict] = {}

        async def capture_job_meta(response):
            if "recom-jobs" in response.url and response.status == 200:
                try:
                    for item in (await response.json()).get("jobDetails") or []:
                        job_id = str(item.get("jobId") or "").strip()
                        if job_id:
                            job_meta_by_id[job_id] = item
                except Exception:
                    pass

        page.on("response", capture_job_meta)

        try:
            await login(page)
            print(f"🤖 Naukri AutoAI: Run cap={cap} applications, max experience={max_exp} yrs.")
            while total_applied < cap:
                await open_recommended_jobs(page)
                applied_this_round = False
                for tab in RECOMMENDATION_TABS:
                    if not await open_tab(page, tab):
                        continue
                    selected = await select_jobs(page, job_meta_by_id, max_experience_years=max_exp)
                    if not selected:
                        print("🤖 Naukri AutoAI: No unapplied jobs found on this tab. Checking another tab...")
                        await human_delay(1, 2)
                        continue
                    if await apply_to_selected(page, llm, resume, system_prompt, human_prompt, selected):
                        total_applied += len(selected)
                    applied_this_round = True
                    break

                if not applied_this_round:
                    print("🤖 Naukri AutoAI: No eligible unapplied jobs left on any tab. Stopping bot.")
                    break
            else:
                print(f"🤖 Naukri AutoAI: Applied to {total_applied} jobs. Cap of {cap} reached. Stopping bot.")
            return {"ok": True, "applied": total_applied}
        except Exception as e:
            print(f"❌ Naukri AutoAI Error: {e}")
            return {"ok": False, "error": str(e), "applied": total_applied}
        finally:
            save_and_print_report()
            print("🤖 Naukri AutoAI: Powering down...")
            await browser.close()

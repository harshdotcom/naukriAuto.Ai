import random
from playwright.async_api import async_playwright
from app.utils.human import human_delay, human_typing, human_mouse_move
from app.bot.handle_questions import handle_questionnaire
import re
from langchain_groq import ChatGroq
from app.bot.handle_login import handleLogin
from app.bot.open_job_page import openJobPage
from app.bot.select_jobs import selectJobInBulk
from app.bot.apply_to_jobs import applyInBulk
from app.utils.report import save_and_print_report

async def run_bot(llm:ChatGroq, resume:str, system_prompt:str, human_prompt:str):
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,
            slow_mo=random.randint(40, 80)
        )

        context = await browser.new_context(
            viewport={'width': 1280, 'height': 720},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        )

        page = await context.new_page()

        # Passively capture Naukri's recom-jobs metadata so company-site & walk-in jobs
        # (which have no quick-apply checkbox) are still saved to the dashboard & email digest.
        job_meta_by_id: dict[str, dict] = {}

        async def _capture_job_meta(response):
            if "recom-jobs" in response.url and response.status == 200:
                try:
                    data = await response.json()
                    for item in data.get("jobDetails") or []:
                        jid = str(item.get("jobId") or "").strip()
                        if jid:
                            job_meta_by_id[jid] = item
                except Exception:
                    pass

        page.on("response", _capture_job_meta)

        try:
            await handleLogin(page)
            total_jobs_applied = 0
            threshold = 100


            while True:  
                await openJobPage(page)

                tabs_to_check = [
                    'button.tab-list-item:has-text("Applies")',
                    'button.tab-list-item:has-text("Handpicked for you")',
                    'button.tab-list-item:has-text("Profile")',
                    'button.tab-list-item:has-text("Preferences")',
                    'button.tab-list-item:has-text("You might like")'
                ]

                applied_in_round = False
                for tab_locator in tabs_to_check:
                    if tab_locator:
                        print(f"🤖 Naukri AutoAI: Checking tab {tab_locator}...")
                        try:
                            tab = page.locator(tab_locator).first
                            if await tab.is_visible():
                                await tab.click()
                                await human_delay(1.5, 2.5)
                                try:
                                    await page.wait_for_selector('article.jobTuple', timeout=10000)
                                except Exception:
                                    pass
                            else:
                                print(f"🤖 Naukri AutoAI: Tab not visible: {tab_locator}")
                                continue
                        except Exception as e:
                            print(f"🤖 Naukri AutoAI: Could not click tab: {e}")
                            continue

                    # BATCH SELECTION
                    selected_jobs = await selectJobInBulk(page, job_meta_by_id=job_meta_by_id)
                    count_jobs_selected = len(selected_jobs)

                    if count_jobs_selected > 0:
                        applied = await applyInBulk(page, llm, resume, system_prompt, human_prompt, selected_jobs)
                        if applied:
                            total_jobs_applied += count_jobs_selected
                        applied_in_round = True
                        break
                    else:
                        print(f"🤖 Naukri AutoAI: No unapplied jobs found on this tab. Checking another tab...")
                        await human_delay(1, 2)

                if not applied_in_round:
                    print("🤖 Naukri AutoAI: No eligible unapplied jobs left on any tab. Stopping bot.")
                    break

                if total_jobs_applied >= threshold:
                    print(f"🤖 Naukri AutoAI: Applied to {total_jobs_applied} jobs. Threshold of {threshold} reached. Stopping bot.")
                    break  
                
                        

                

        except Exception as e:
            print(f"Error: {e}")
            await human_delay(20, 40)

        finally:
            save_and_print_report()
            print("🤖 Naukri AutoAI: Powering down...")
            await browser.close()
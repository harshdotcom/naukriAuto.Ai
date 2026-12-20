from playwright.async_api import Page

from app.core.human import human_delay

RECOMMENDED_JOBS_URL = "https://www.naukri.com/mnjuser/recommendedjobs"

# Recommendation tabs, tried in order until one has selectable jobs.
RECOMMENDATION_TABS = (
    "Applies",
    "Handpicked for you",
    "Profile",
    "Preferences",
    "You might like",
)


async def open_recommended_jobs(page: Page) -> None:
    print("🤖 Naukri AutoAI: Navigating to Jobs...")
    await page.goto(RECOMMENDED_JOBS_URL, wait_until="load")
    try:
        await page.wait_for_selector("article.jobTuple", timeout=15000)
    except Exception as e:
        print(f"🤖 Naukri AutoAI: Could not find job listings, continuing anyway... {e}")
    await human_delay(4, 7)


async def open_tab(page: Page, name: str) -> bool:
    """Click a recommendation tab. Returns False if it isn't visible."""
    print(f"🤖 Naukri AutoAI: Checking tab '{name}'...")
    try:
        tab = page.locator(f'button.tab-list-item:has-text("{name}")').first
        if not await tab.is_visible():
            print(f"🤖 Naukri AutoAI: Tab not visible: {name}")
            return False
        await tab.click()
        await human_delay(1.5, 2.5)
        try:
            await page.wait_for_selector("article.jobTuple", timeout=10000)
        except Exception:
            pass
        return True
    except Exception as e:
        print(f"🤖 Naukri AutoAI: Could not click tab '{name}': {e}")
        return False

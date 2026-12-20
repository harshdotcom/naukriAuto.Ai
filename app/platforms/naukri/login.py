from playwright.async_api import Page

from app.core import settings
from app.core.human import human_delay, human_mouse_move, human_typing

HOME_URL = "https://www.naukri.com"
# Only reachable when signed in; Naukri redirects signed-out visitors to its login page.
ACCOUNT_URL = "https://www.naukri.com/mnjuser/homepage"


async def _has_session(page: Page) -> bool:
    try:
        await page.goto(ACCOUNT_URL, wait_until="domcontentloaded", timeout=30000)
        await human_delay(1.5, 2.5)
    except Exception:
        return False
    url = page.url.lower()
    return "/mnjuser/" in url and "login" not in url


async def login(page: Page) -> None:
    print("🤖 Naukri AutoAI: Initiating Human Sequence...")
    await page.goto(HOME_URL, wait_until="domcontentloaded", timeout=60000)
    await human_delay(2, 4)

    login_btn = page.locator("text=Login").first
    try:
        await login_btn.wait_for(state="visible", timeout=10000)
    except Exception:
        # No Login button: a saved browser profile is probably still signed in.
        if await _has_session(page):
            print("✅ Naukri AutoAI: Already signed in (saved browser profile).")
            return
        raise RuntimeError("Naukri's Login button was not found and no signed-in session exists.")

    email = settings.get_str("NAUKRI_EMAIL")
    password = settings.get_str("NAUKRI_PASSWORD")
    if not email or not password:
        raise RuntimeError("Naukri credentials are not set (Settings → Naukri).")

    await login_btn.click()
    await human_delay(1, 2)
    await human_typing(page.locator("//input[@placeholder='Enter your active Email ID / Username']"), email)
    await human_typing(page.locator("//input[@placeholder='Enter your password']"), password)
    await page.click("//button[@type='submit']")

    await page.wait_for_selector(".nI-gNb-header__logo", timeout=15000)
    print("✅ Naukri AutoAI: Logged in. Cooling down...")
    await human_mouse_move(page)
    await human_delay(6, 10)

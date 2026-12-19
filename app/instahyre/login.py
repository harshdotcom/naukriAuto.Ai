import os
from dotenv import load_dotenv
from playwright.async_api import Page

from app.utils.human import human_delay, human_typing

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOGIN_URL = "https://www.instahyre.com/login/"
OPPORTUNITIES_URL = "https://www.instahyre.com/candidate/opportunities/"


def get_instahyre_credentials() -> tuple[str, str]:
    load_dotenv(os.path.join(BASE_DIR, ".env"), override=True)
    email = os.getenv("INSTAHYRE_EMAIL", "").strip()
    password = os.getenv("INSTAHYRE_PASSWORD", "").strip()
    return email, password


def is_instahyre_configured() -> bool:
    email, password = get_instahyre_credentials()
    return bool(email and password)


async def _is_logged_in(page: Page) -> bool:
    url = (page.url or "").lower()
    if "/candidate/" in url and "/login" not in url:
        return True
    try:
        opp_nav = page.locator('a[href*="/candidate/opportunities"], text=SIGN OUT, text=OPPORTUNITIES').first
        return await opp_nav.is_visible(timeout=800)
    except Exception:
        return False


async def handle_instahyre_login(page: Page) -> bool:
    """Log into Instahyre using verified form selectors, falling back to manual login if needed."""
    email, password = get_instahyre_credentials()
    print("🤖 Instahyre AutoAI: Opening Instahyre login page...")
    await page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
    await human_delay(2, 3)

    if await _is_logged_in(page):
        print("✅ Instahyre AutoAI: Already signed in.")
        return True

    if email and password:
        email_input = page.locator('input#email, input[name="email"]').first
        password_input = page.locator('input#password, input[name="password"]').first
        submit_btn = page.locator('button[type="submit"]:has-text("Log in"), button.btn-filled.success[type="submit"]').first

        await email_input.wait_for(state="visible", timeout=15000)
        await email_input.click()
        await email_input.fill("")
        await human_typing(email_input, email)
        await human_delay(0.4, 0.9)

        await password_input.click()
        await password_input.fill("")
        await human_typing(password_input, password)
        await human_delay(0.5, 1.0)

        await submit_btn.click()
        print("🔐 Instahyre AutoAI: Credentials submitted. Waiting for dashboard...")

        # Wait up to 25s for redirect after normal login
        for _ in range(25):
            await page.wait_for_timeout(1000)
            if await _is_logged_in(page):
                print("✅ Instahyre AutoAI: Logged in successfully.")
                await human_delay(2, 3)
                return True

        print(
            "⚠️ Instahyre AutoAI: Automatic login did not redirect yet (check password, 2FA, or CAPTCHA in the browser window). "
            "Waiting up to 120 seconds for manual completion..."
        )
    else:
        print(
            "ℹ️ Instahyre AutoAI: INSTAHYRE_EMAIL / INSTAHYRE_PASSWORD not set in .env. "
            "Please sign in directly in the open browser window (waiting up to 180 seconds)..."
        )

    max_wait = 120 if (email and password) else 180
    for _ in range(max_wait):
        await page.wait_for_timeout(1000)
        if await _is_logged_in(page):
            print("✅ Instahyre AutoAI: Signed in! Continuing...")
            await human_delay(2, 3)
            return True

    print("❌ Instahyre AutoAI: Login timed out.")
    return False

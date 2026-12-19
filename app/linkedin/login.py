from playwright.async_api import Page

from app.utils.human import human_delay, human_typing


async def handle_linkedin_login(page: Page, email: str, password: str) -> bool:
    print("🤖 LinkedIn AutoAI: Opening LinkedIn login page...")
    await page.goto("https://www.linkedin.com/login/", wait_until="domcontentloaded", timeout=60000)
    await human_delay(1.5, 2.5)

    if "feed" in page.url.lower():
        print("✅ LinkedIn AutoAI: Already logged in (persistent session restored).")
        return True

    if email and password:
        try:
            username = page.get_by_label("Email or phone", exact=True).locator("visible=true").first
            pw_input = page.get_by_label("Password", exact=True).locator("visible=true").first
            submit_btn = page.get_by_role("button", name="Sign in", exact=True).locator("visible=true").first

            await username.click()
            await username.fill("")
            await human_typing(username, email)

            await pw_input.click()
            await pw_input.fill("")
            await human_typing(pw_input, password)

            await submit_btn.click()
            print("🔐 LinkedIn AutoAI: Credentials submitted. Complete 2FA/checkpoint in browser if prompted...")
        except Exception as e:
            print(f"⚠️ LinkedIn AutoAI: Could not auto-fill login form ({e}). Please sign in manually in the browser...")
    else:
        print("ℹ️ LinkedIn AutoAI: LINKEDIN_EMAIL / LINKEDIN_PASSWORD blank in .env. Please sign in manually in the browser...")

    try:
        await page.wait_for_url("**/feed/**", timeout=180000)
        print("✅ LinkedIn AutoAI: Login confirmed.")
        await human_delay(2, 3)
        return True
    except Exception:
        if "linkedin.com/jobs" in page.url.lower() or "linkedin.com/feed" in page.url.lower():
            print("✅ LinkedIn AutoAI: Session active.")
            return True
        print("❌ LinkedIn AutoAI: Login timed out.")
        return False

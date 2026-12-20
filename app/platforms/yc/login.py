"""Sign-in for Work at a Startup.

YC signs you in with a magic link (an email with a sign-in link) or a YC account password, so the bot never
handles credentials: it opens the sign-in page in a second tab and waits while you sign in there. The session
is kept in the bot's browser profile (or your own Chrome in extension mode), so this is normally needed once.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from app.platforms.yc.jobs import BASE_URL, LOGIN_URL, parse_page_data

LOGIN_WAIT_SECONDS = 10 * 60

# Runs inside a workatastartup.com tab, so the request carries the browser's own cookies in every browser mode.
_FETCH_JS = """async (url) => {
  const r = await fetch(url, {credentials: "include", redirect: "manual", headers: {Accept: "text/html,application/xhtml+xml"}});
  if (r.type === "opaqueredirect" || (r.status >= 300 && r.status < 400)) return {status: 302, text: ""};
  return {status: r.status, text: r.ok ? await r.text() : ""};
}"""


async def ensure_on_site(page) -> None:
    if not page.url.startswith(BASE_URL):
        await page.goto(f"{BASE_URL}/", wait_until="domcontentloaded", timeout=60000)


async def fetch_page_data(page, path_or_url: str) -> tuple[int, dict[str, Any] | None]:
    """GET a workatastartup.com page from inside the tab; return (status, Inertia page data). 302 = signed out."""
    url = path_or_url if path_or_url.startswith("http") else f"{BASE_URL}{path_or_url}"
    result = await page.evaluate(_FETCH_JS, url)
    return int(result["status"]), parse_page_data(result["text"]) if result["text"] else None


async def is_logged_in(page) -> bool:
    """Signed-out visitors are redirected away from /companies, and their pages carry nav.paths.logout = null."""
    try:
        await ensure_on_site(page)
        status, data = await fetch_page_data(page, "/companies")
        if status != 200:
            return False
        nav = ((data or {}).get("props") or {}).get("nav") or {}
        return bool((nav.get("paths") or {}).get("logout"))
    except Exception as e:
        print(f"⚠️ YC AutoAI: Could not check sign-in status: {e}")
        return False


async def handle_yc_login(page) -> bool:
    if await is_logged_in(page):
        print("✅ YC AutoAI: Already signed in to Work at a Startup.")
        return True

    print("🔐 YC AutoAI: Please sign in to Work at a Startup in the new browser tab.")
    print("   Enter your email and open the sign-in link YC emails you IN THIS BROWSER WINDOW")
    print("   (copy the link from the email into this window's address bar), or use your YC password.")
    print(f"   Waiting up to {LOGIN_WAIT_SECONDS // 60} minutes…")
    login_tab = None
    try:
        login_tab = await page.context.new_page()
        await login_tab.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
        await login_tab.bring_to_front()
    except Exception as e:
        print(f"⚠️ YC AutoAI: Could not open the sign-in page: {e}")

    deadline = time.monotonic() + LOGIN_WAIT_SECONDS
    last_note = time.monotonic()
    try:
        while time.monotonic() < deadline:
            await asyncio.sleep(5)
            if await is_logged_in(page):
                print("✅ YC AutoAI: Signed in. Your session is saved for next time.")
                return True
            if time.monotonic() - last_note > 60:
                last_note = time.monotonic()
                left = int((deadline - time.monotonic()) // 60)
                print(f"⏳ YC AutoAI: Still waiting for sign-in ({left} min left)…")
    finally:
        if login_tab is not None:
            try:
                if not login_tab.is_closed():
                    await login_tab.close()
            except Exception:
                pass
        try:
            await page.bring_to_front()
        except Exception:
            pass

    print("❌ YC AutoAI: Sign-in timed out. Start the run again when you're ready to sign in.")
    return False

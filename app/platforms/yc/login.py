"""Sign-in for Work at a Startup.

YC signs you in with a magic link (an email with a sign-in link) or a YC account password, so the bot never
handles credentials: it opens the sign-in page in a second tab and waits while you sign in there. The session
is kept in the bot's browser profile (or your own Chrome in extension mode), so this is normally needed once.
"""

from __future__ import annotations

import asyncio
import os
import time
from typing import Any

from app.core import settings
from app.platforms.yc.jobs import BASE_URL, LOGIN_URL, parse_page_data

PASSWORD_LOGIN_URL = "https://account.ycombinator.com/?continue=https%3A%2F%2Fwww.workatastartup.com%2F"
LOGIN_WAIT_SECONDS = 10 * 60
POLL_INTERVAL_SECONDS = 3

# Runs inside a workatastartup.com tab, so the request carries the browser's own cookies in every browser mode.
_FETCH_JS = """async (url) => {
  const r = await fetch(url, {credentials: "include", redirect: "manual", headers: {Accept: "text/html,application/xhtml+xml"}});
  if (r.type === "opaqueredirect" || (r.status >= 300 && r.status < 400)) return {status: 302, text: ""};
  return {status: r.status, text: r.ok ? await r.text() : ""};
}"""


def _safe_url(url: str) -> str:
    """Strip query/fragment so magic-link tokens or emails never appear in logs."""
    return (url or "").split("?", 1)[0].split("#", 1)[0]


def _all_open_pages(page) -> list[Any]:
    try:
        return [p for p in page.context.pages if not p.is_closed()]
    except Exception:
        return []


def _find_site_page(page):
    """Prefer any open workatastartup.com tab in the same browser context."""
    open_pages = _all_open_pages(page)
    for p in open_pages:
        try:
            if p.url.startswith(BASE_URL):
                return p
        except Exception:
            continue
    return page if (not page.is_closed()) else (open_pages[0] if open_pages else None)


async def ensure_on_site(page) -> None:
    if not page.url.startswith(BASE_URL):
        await page.goto(f"{BASE_URL}/", wait_until="domcontentloaded", timeout=60000)


async def fetch_page_data(page, path_or_url: str) -> tuple[int, dict[str, Any] | None]:
    """GET a workatastartup.com page from inside the tab; return (status, Inertia page data). 302 = signed out."""
    url = path_or_url if path_or_url.startswith("http") else f"{BASE_URL}{path_or_url}"
    result = await page.evaluate(_FETCH_JS, url)
    return int(result["status"]), parse_page_data(result["text"]) if result["text"] else None


async def _auth_state(page) -> tuple[bool, str]:
    """Check whether the browser context is signed in to workatastartup.com; return (logged_in, reason)."""
    target = _find_site_page(page)
    if target is None:
        return False, "browser window was closed"
    try:
        await ensure_on_site(target)
        status, data = await fetch_page_data(target, "/companies")
        if status == 302:
            return False, "signed out (redirected to login)"
        if status != 200:
            return False, f"unexpected HTTP {status} on /companies"
        props = (data or {}).get("props") or {}
        nav = props.get("nav") or {}
        paths = nav.get("paths") or {}
        if paths.get("logout"):
            return True, "nav.paths.logout"
        for key in ("currentUser", "user", "candidate"):
            if props.get(key):
                return True, f"props.{key}"
        component = (data or {}).get("component") or "unknown"
        return False, f"HTTP 200 ({component}) without logout link — finish sign-in/onboarding in the browser"
    except Exception as e:
        return False, f"check failed: {e}"


async def is_logged_in(page) -> bool:
    """Signed-out visitors are redirected away from /companies, and their pages carry nav.paths.logout = null."""
    ok, reason = await _auth_state(page)
    if not ok and reason.startswith("check failed:"):
        print(f"⚠️ YC AutoAI: Could not check sign-in status: {reason}")
    return ok


def _yc_credentials() -> tuple[str, str]:
    """Read optional YC credentials without logging or exposing values."""
    username = (
        settings.get_str("YC_EMAIL")
        or os.getenv("YCOMBIUSERNAME")
        or os.getenv("YC_USERNAME")
        or ""
    ).strip()
    password = (
        settings.get_str("YC_PASSWORD")
        or os.getenv("YCOMBIPASSWORD")
        or ""
    ).strip()
    return username, password


async def _attempt_password_login(login_tab, page, username: str, password: str) -> bool:
    """Drive YC's two-step username -> password login form safely (never submits Sign up)."""
    print("🔐 YC AutoAI: Signing in with your configured YC username/email and password…")
    user_input = login_tab.locator('input#ycid-input, input[name="username"]').first
    await user_input.wait_for(state="visible", timeout=15000)
    await user_input.fill(username)
    await login_tab.locator('button[type="submit"]').first.click()

    pw_input = login_tab.locator('input#password-input, input[type="password"]').first
    try:
        await pw_input.wait_for(state="visible", timeout=15000)
    except Exception:
        print("⚠️ YC AutoAI: Password field did not appear — finish signing in manually in that tab.")
        return False

    body_text = (await login_tab.locator("body").inner_text()).lower()
    if "couldn't find an account" in body_text or "sign up to access" in body_text:
        print("❌ YC AutoAI: YC couldn't find an account for that username/email (won't create a new account).")
        print("   Check YCOMBIUSERNAME / YC_EMAIL in .env, or sign in manually in the browser tab.")
        return False

    submit_btn = login_tab.locator('button[type="submit"]').first
    submit_label = ((await submit_btn.inner_text()) or "").strip().lower()
    if "sign up" in submit_label:
        print("❌ YC AutoAI: Stopped because YC showed a Sign up form instead of Log in.")
        print("   Verify your YC username/email in .env or sign in manually in the browser tab.")
        return False

    await pw_input.fill(password)
    await submit_btn.click()

    # Wait briefly for redirect and confirm active session on workatastartup.com
    for _ in range(10):
        await asyncio.sleep(2)
        ok, reason = await _auth_state(page)
        if ok:
            print(f"✅ YC AutoAI: Signed in with YC credentials ({reason}). Session saved for next time.")
            return True
        try:
            err_text = (await login_tab.locator("body").inner_text()).lower()
            if any(k in err_text for k in ("incorrect password", "invalid username", "invalid password", "wrong password", "too many attempts")):
                print("❌ YC AutoAI: YC rejected the username/password. Check YCOMBIUSERNAME / YCOMBIPASSWORD in .env.")
                return False
            if any(k in err_text for k in ("verification code", "two-factor", "2fa", "check your email", "captcha")):
                print("ℹ️ YC AutoAI: Additional verification requested — please finish it in the open Chrome tab.")
                return False
        except Exception:
            pass

    print("ℹ️ YC AutoAI: Submitted YC credentials; waiting for sign-in redirect to finish…")
    return False


async def handle_yc_login(page) -> bool:
    ok, reason = await _auth_state(page)
    if ok:
        print("✅ YC AutoAI: Already signed in to Work at a Startup.")
        return True

    username, password = _yc_credentials()
    login_tab = None
    auto_login_tried = False

    if username and password:
        try:
            login_tab = await page.context.new_page()
            await login_tab.goto(PASSWORD_LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
            await login_tab.bring_to_front()
            auto_login_tried = True
            if await _attempt_password_login(login_tab, page, username, password):
                if not login_tab.is_closed():
                    await login_tab.close()
                if not page.is_closed():
                    await page.bring_to_front()
                return True
        except Exception as e:
            print(f"⚠️ YC AutoAI: Automated password sign-in hit an error: {e}")

        ok, reason = await _auth_state(page)
        if ok:
            if login_tab is not None and not login_tab.is_closed():
                await login_tab.close()
            if not page.is_closed():
                await page.bring_to_front()
            print(f"✅ YC AutoAI: Signed in ({reason}). Session saved for next time.")
            return True

    if not auto_login_tried:
        print("🔐 YC AutoAI: Please sign in to Work at a Startup in the new browser tab.")
        print("   Option 1 (magic link): Enter your email → click 'Send login link' → open the email,")
        print("            RIGHT-CLICK the login link → 'Copy Link Address', and PASTE it into THIS")
        print("            Chrome window's address bar (clicking it directly opens the wrong browser!).")
        print("   Option 2 (password): Click 'Log in with username and password instead' in that tab.")
        print("   Note: 'Continue with Google' is often blocked in automated browser windows.")
        try:
            login_tab = await page.context.new_page()
            await login_tab.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
            await login_tab.bring_to_front()
        except Exception as e:
            print(f"⚠️ YC AutoAI: Could not open the sign-in page: {e}")

    print(f"   Waiting up to {LOGIN_WAIT_SECONDS // 60} minutes…")

    deadline = time.monotonic() + LOGIN_WAIT_SECONDS
    last_note = time.monotonic()
    last_status_msg = reason
    last_login_url = ""
    closed_notice_printed = False

    try:
        while time.monotonic() < deadline:
            await asyncio.sleep(POLL_INTERVAL_SECONDS)

            if not _all_open_pages(page):
                print("❌ YC AutoAI: Browser window was closed before sign-in finished.")
                return False

            # Track login tab progress (query stripped so magic-link tokens are never logged)
            if login_tab is not None:
                try:
                    if login_tab.is_closed():
                        if not closed_notice_printed:
                            closed_notice_printed = True
                            print("ℹ️ YC AutoAI: Sign-in tab closed — checking if your session is active…")
                    else:
                        cur = _safe_url(login_tab.url)
                        if cur and cur != last_login_url:
                            last_login_url = cur
                            if "account.ycombinator.com/google" in cur:
                                print("⚠️ YC AutoAI: Google sign-in detected — if Google blocks it, go back and use the email magic link or YC password instead.")
                            elif "workatastartup.com" in cur and cur.rstrip("/") != BASE_URL:
                                print(f"🔎 YC AutoAI: Checking sign-in after redirect to {cur}…")
                except Exception:
                    pass

            ok, reason = await _auth_state(page)
            if ok:
                print(f"✅ YC AutoAI: Signed in ({reason}). Your session is saved for next time.")
                return True

            if reason != last_status_msg:
                last_status_msg = reason
                print(f"ℹ️ YC AutoAI: Sign-in status: {reason}")

            if time.monotonic() - last_note > 60:
                last_note = time.monotonic()
                left = max(0, int((deadline - time.monotonic()) // 60))
                tab_hint = f" (tab: {last_login_url})" if last_login_url else ""
                print(f"⏳ YC AutoAI: Still waiting for sign-in ({left} min left) — {reason}{tab_hint}")
    finally:
        if login_tab is not None:
            try:
                if not login_tab.is_closed():
                    await login_tab.close()
            except Exception:
                pass
        try:
            if not page.is_closed():
                await page.bring_to_front()
        except Exception:
            pass

    print("❌ YC AutoAI: Sign-in timed out. Make sure the magic link is pasted into THIS bot Chrome window, then start the run again.")
    return False

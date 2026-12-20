"""Opens the browser every bot drives, according to the ``BROWSER`` setting.

* ``chrome``   — the real Google Chrome installed on this computer, with a
  dedicated AutoAI profile per site (``data/browser_profiles/chrome/<site>``).
  Logins, cookies and 2FA trust persist between runs, and sites see a genuine
  Chrome build. Your everyday Chrome profile is never touched.
* ``extension`` — your everyday Chrome, through the AutoAI Bridge extension
  (``extension/``). The bot works in its own "AutoAI" window but with your
  real profile, logins and extensions. Requires the dashboard to be running.
* ``chromium`` — Playwright's bundled Chromium (the original behaviour).
"""

from __future__ import annotations

import os
import shutil
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from playwright.async_api import Page, Playwright

from app.core import settings
from app.core.paths import BROWSER_PROFILES_DIR

CHROME = "chrome"
CHROMIUM = "chromium"
EXTENSION = "extension"
MODES = (CHROME, EXTENSION, CHROMIUM)


class BrowserUnavailable(RuntimeError):
    """The configured browser can't be started (not installed, profile locked, …)."""


def browser_mode() -> str:
    mode = settings.get_str("BROWSER").lower()
    return mode if mode in MODES else CHROME


def _chrome_candidates() -> list[Path]:
    """Google Chrome stable locations Playwright's ``channel="chrome"`` looks in."""
    if sys.platform == "darwin":
        return [
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ]
    if os.name == "nt":
        roots = [os.environ.get(v) for v in ("LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)")]
        return [Path(r) / "Google/Chrome/Application/chrome.exe" for r in roots if r]
    found = shutil.which("google-chrome") or shutil.which("google-chrome-stable")
    return [Path("/opt/google/chrome/chrome")] + ([Path(found)] if found else [])


def chrome_executable() -> Path | None:
    return next((p for p in _chrome_candidates() if p.is_file()), None)


def chrome_profile_dir(platform: str) -> Path:
    return BROWSER_PROFILES_DIR / CHROME / platform


@asynccontextmanager
async def open_browser(
    playwright: Playwright,
    platform: str,
    *,
    viewport: dict[str, int],
    slow_mo: float = 0,
    chromium_user_agent: str | None = None,
    chromium_profile_dir: str | Path | None = None,
) -> AsyncIterator[Page]:
    """Yield a ready page; the browser closes when the block exits.

    ``chromium_user_agent`` / ``chromium_profile_dir`` only apply in Chromium
    mode, preserving each bot's original setup. Real Chrome always uses its
    own user agent (a spoofed one would contradict the real browser).
    """
    mode = browser_mode()

    if mode == EXTENSION:
        async with _open_through_extension(playwright, platform, slow_mo) as page:
            yield page
        return

    if mode == CHROME:
        if chrome_executable() is None:
            raise BrowserUnavailable(
                "Google Chrome is not installed. Install it from https://www.google.com/chrome/ "
                "or switch Settings → Browser to 'Bundled Chromium'."
            )
        profile = chrome_profile_dir(platform)
        profile.mkdir(parents=True, exist_ok=True)
        try:
            context = await playwright.chromium.launch_persistent_context(
                user_data_dir=str(profile),
                channel="chrome",
                headless=False,
                slow_mo=slow_mo,
                viewport=viewport,
            )
        except Exception as e:
            if "ProcessSingleton" in str(e) or "in use" in str(e).lower():
                raise BrowserUnavailable(
                    f"The AutoAI Chrome profile for {platform} is already open. "
                    "Close that Chrome window (or stop the other run) and try again."
                ) from e
            raise
        print(f"🌐 AutoAI: Using Google Chrome (profile: {profile}).", flush=True)
        page = context.pages[0] if context.pages else await context.new_page()
        try:
            yield page
        finally:
            await context.close()
        return

    if chromium_profile_dir:
        context = await playwright.chromium.launch_persistent_context(
            user_data_dir=str(chromium_profile_dir), headless=False, slow_mo=slow_mo, viewport=viewport,
        )
        print("🌐 AutoAI: Using bundled Chromium.", flush=True)
        page = context.pages[0] if context.pages else await context.new_page()
        try:
            yield page
        finally:
            await context.close()
        return

    browser = await playwright.chromium.launch(headless=False, slow_mo=slow_mo)
    context = await browser.new_context(viewport=viewport, user_agent=chromium_user_agent)
    print("🌐 AutoAI: Using bundled Chromium.", flush=True)
    try:
        yield await context.new_page()
    finally:
        await browser.close()


@asynccontextmanager
async def _open_through_extension(playwright: Playwright, platform: str, slow_mo: float) -> AsyncIterator[Page]:
    from app.core.extension_relay import read_state

    state = read_state()
    if state is None:
        raise BrowserUnavailable(
            "The dashboard isn't running. Start it with `python dashboard.py` — it links the bots "
            "to your Chrome through the AutoAI Bridge extension."
        )
    if not state.get("extension_connected"):
        raise BrowserUnavailable(
            "The AutoAI Bridge extension isn't connected. Open Chrome and check that the extension is "
            "installed and enabled (chrome://extensions → Load unpacked → the project's extension folder)."
        )
    if state.get("busy"):
        raise BrowserUnavailable("Another AutoAI run is already using your Chrome. Wait for it to finish or stop it.")

    endpoint = f"ws://127.0.0.1:{state['port']}/cdp?token={state['token']}"
    try:
        browser = await playwright.chromium.connect_over_cdp(endpoint, slow_mo=slow_mo, timeout=60000)
    except Exception as e:
        raise BrowserUnavailable(f"Could not reach your Chrome through the AutoAI Bridge extension: {e}") from e

    print(f"🌐 AutoAI: Using your Chrome via the AutoAI Bridge extension ({platform} opens its own AutoAI window).", flush=True)
    context = browser.contexts[0]
    page = context.pages[0] if context.pages else await context.new_page()
    try:
        yield page
    finally:
        for open_page in list(context.pages):  # closes only the bot's tabs, never your own
            try:
                await open_page.close()
            except Exception:
                pass
        try:
            await browser.close()  # disconnects; the relay never closes your Chrome
        except Exception:
            pass

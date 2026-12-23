from urllib.parse import parse_qs, unquote, urlparse

from app.platforms.linkedin.daily_limit import DailySubmissionLimitReached, stop_if_daily_submission_limit_visible
from app.core.human import human_delay

# Exact 2026 Easy Apply button selector on the job detail card — intentionally excludes the
# "Easy Apply" search filter pill at the top of the page.
EASY_APPLY_SELECTOR = (
    "button[aria-label='Easy Apply to this job']:visible, "
    "button[aria-label^='Easy Apply to ']:visible, "
    "a[aria-label^='Easy Apply to ']:visible, "
    ".jobs-apply-button:visible"
)

EXTERNAL_APPLY_SELECTOR = (
    "a[aria-label='Apply on company website']:visible, "
    "a[aria-label*='company website' i]:visible, "
    "a[href*='/safety/go/']:visible, "
    "button[aria-label='Apply on company website']:visible, "
    "a.jobs-apply-button:visible"
)

DIALOG_ROOT_SELECTOR = "dialog[open], [role='dialog'], .jobs-easy-apply-modal, .artdeco-modal"


def _unwrap_external_url(raw_url: str) -> str:
    """Unwrap LinkedIn /safety/go/?url=... and /redir/redirect?url=... wrappers."""
    if not raw_url:
        return ""
    cleaned = raw_url.strip()
    if cleaned == "about:blank":
        return ""
    try:
        parsed = urlparse(cleaned)
        if "linkedin.com" in parsed.netloc.lower() and (
            "/safety/go" in parsed.path.lower() or "/redir/" in parsed.path.lower()
        ):
            qs = parse_qs(parsed.query)
            target = (qs.get("url") or qs.get("target") or [""])[0]
            if target:
                return unquote(target)
        if "linkedin.com" not in parsed.netloc.lower() and parsed.scheme in {"http", "https"}:
            return cleaned
    except Exception:
        pass
    return ""


async def _has_easy_apply_dialog(page) -> bool:
    try:
        dlg = page.locator(DIALOG_ROOT_SELECTOR).first
        return await dlg.count() > 0 and await dlg.is_visible(timeout=800)
    except Exception:
        return False


async def inspect_apply_button(page) -> tuple[str, str]:
    """
    Inspect the job detail apply control on both classic and 2026 AI LinkedIn UIs.
    Returns (mode, direct_external_url) where mode is:
      'easy_apply' | 'external' | 'already_applied' | 'missing'
    """
    await stop_if_daily_submission_limit_visible(page)

    # Explicit "Applied" confirmation badge on detail pane (not "clicked apply"!)
    try:
        applied_badge = page.locator(
            ".jobs-s-apply span:text-is('Applied'):visible, "
            ".artdeco-inline-feedback:has-text('Applied'):visible, "
            "span:text-is('Applied'):visible"
        ).first
        if await applied_badge.count() > 0:
            return "already_applied", ""
    except Exception:
        pass

    # 1. Check new 2026 external Apply link first (has exact /safety/go/?url=... career URL)
    ext_loc = page.locator(EXTERNAL_APPLY_SELECTOR).first
    try:
        if await ext_loc.count() > 0:
            txt = ((await ext_loc.inner_text(timeout=1000)) or "").strip().lower()
            aria = ((await ext_loc.get_attribute("aria-label")) or "").strip().lower()
            if "easy apply" not in txt and "easy apply" not in aria:
                href = ((await ext_loc.get_attribute("href")) or "").strip()
                direct_url = _unwrap_external_url(href)
                return "external", direct_url
    except Exception:
        pass

    # 2. Check Easy Apply button (strictly job-detail button, never the search filter pill!)
    apply_loc = page.locator(EASY_APPLY_SELECTOR).first
    try:
        await apply_loc.wait_for(state="visible", timeout=6000)
    except Exception:
        await stop_if_daily_submission_limit_visible(page)
        return "missing", ""

    text = ((await apply_loc.inner_text()) or "").strip().lower()
    aria = ((await apply_loc.get_attribute("aria-label")) or "").strip().lower()
    href = ((await apply_loc.get_attribute("href")) or "").strip()

    if "applied" in text and "easy apply" not in text:
        return "already_applied", ""
    if "easy apply" in text or "easy apply" in aria:
        return "easy_apply", ""

    direct_url = _unwrap_external_url(href)
    return "external", direct_url


async def capture_external_apply_url(page, direct_href: str = "", trigger_click: bool = True) -> str:
    """
    Capture the company's external career portal URL AND optionally click the Apply control
    so LinkedIn moves the job to 'In progress -> Clicked apply'.
    """
    if not trigger_click and direct_href:
        return direct_href

    apply_loc = page.locator(EXTERNAL_APPLY_SELECTOR + ", " + EASY_APPLY_SELECTOR).first
    if await apply_loc.count() == 0:
        return direct_href

    resolved_url = direct_href
    if not resolved_url:
        try:
            href = ((await apply_loc.get_attribute("href")) or "").strip()
            resolved_url = _unwrap_external_url(href)
        except Exception:
            pass

    if not trigger_click:
        return resolved_url

    context = page.context
    opened_tabs = []

    def _on_new_page(new_page):
        opened_tabs.append(new_page)

    context.on("page", _on_new_page)
    try:
        await human_delay(1.0, 2.0)
        await apply_loc.click(timeout=6000)
        # Brief pause so LinkedIn registers "In progress -> Clicked apply"
        for _ in range(10):
            if opened_tabs:
                break
            await page.wait_for_timeout(350)

        if opened_tabs:
            tab = opened_tabs[0]
            if not resolved_url:
                try:
                    await tab.wait_for_load_state("domcontentloaded", timeout=4500)
                except Exception:
                    pass
                for _ in range(6):
                    cur = (tab.url or "").strip()
                    unwrapped = _unwrap_external_url(cur)
                    if unwrapped:
                        resolved_url = unwrapped
                        break
                    if cur and cur != "about:blank" and "linkedin.com" not in cur.lower():
                        resolved_url = cur
                        break
                    await page.wait_for_timeout(450)
            else:
                await page.wait_for_timeout(800)
        else:
            await page.wait_for_timeout(1200)
    except Exception as e:
        print(f"⚠️ LinkedIn AutoAI: Could not click external Apply link: {e}")
    finally:
        try:
            context.remove_listener("page", _on_new_page)
        except Exception:
            pass
        for tab in opened_tabs:
            try:
                await tab.close()
            except Exception:
                pass

    return resolved_url


async def click_easy_apply(page) -> bool:
    await stop_if_daily_submission_limit_visible(page)

    try:
        apply_button = page.locator(EASY_APPLY_SELECTOR).first
        await apply_button.wait_for(state="visible", timeout=10000)
        btn_text = ((await apply_button.inner_text()) or "").strip().lower()
        btn_aria = ((await apply_button.get_attribute("aria-label")) or "").strip().lower()
        if "easy apply" not in btn_text and "easy apply" not in btn_aria:
            return False

        await human_delay(1.2, 2.5)
        await apply_button.click()
        print("✅ LinkedIn AutoAI: Clicked 'Easy Apply to this job'.")
        await stop_if_daily_submission_limit_visible(page)
    except DailySubmissionLimitReached:
        raise
    except Exception as e:
        await stop_if_daily_submission_limit_visible(page)
        print(f"⚠️ LinkedIn AutoAI: Easy Apply button not found/clickable: {e}")
        return False

    # Handle optional "Continue applying" modal
    try:
        continue_btn = page.get_by_role("button", name="Continue applying").locator("visible=true").first
        await continue_btn.wait_for(state="visible", timeout=2000)
        await human_delay(0.6, 1.2)
        await continue_btn.click()
        print("✅ LinkedIn AutoAI: Clicked 'Continue applying'.")
        await stop_if_daily_submission_limit_visible(page)
    except DailySubmissionLimitReached:
        raise
    except Exception:
        pass

    # Verify the Easy Apply <dialog open> actually opened before proceeding
    for _ in range(10):
        if await _has_easy_apply_dialog(page):
            await human_delay(0.8, 1.4)
            await stop_if_daily_submission_limit_visible(page)
            return True
        await page.wait_for_timeout(400)

    print("⚠️ LinkedIn AutoAI: Easy Apply dialog did not open after clicking the button.")
    return False

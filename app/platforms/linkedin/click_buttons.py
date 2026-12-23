import re

from app.core.human import human_delay

DIALOG_SELECTOR = "dialog[open], [role='dialog'], .jobs-easy-apply-modal, .artdeco-modal"

_NEXT_OR_REVIEW_NAME = re.compile(r"^(continue to next step|review your application|review|next)$", re.IGNORECASE)
_SUBMIT_NAME = re.compile(r"^submit(\s+application)?$", re.IGNORECASE)
_DISMISS_NAME = re.compile(r"^(dismiss|close)$", re.IGNORECASE)

DISMISS_SELECTORS = [
    "button[aria-label='Dismiss']",
    "button[data-test-modal-close-btn]",
    "button.artdeco-modal__dismiss",
    "button:has(svg[data-test-icon='close-medium'])",
]


def get_active_dialog(page):
    """Return the active Easy Apply dialog locator (supports 2026 <dialog open> and classic modals)."""
    return page.locator(DIALOG_SELECTOR).last


async def _find_dialog_button(dialog, name_pattern: re.Pattern):
    """Find a visible enabled button by accessible name or trimmed inner text (handles nested spans)."""
    loc = dialog.get_by_role("button", name=name_pattern)
    try:
        cnt = await loc.count()
        for i in range(cnt):
            btn = loc.nth(i)
            if await btn.is_visible(timeout=300) and await btn.is_enabled():
                return btn
    except Exception:
        pass

    # Fallback: scan buttons by trimmed innerText
    btns = dialog.locator("button")
    try:
        cnt = await btns.count()
        for i in range(cnt):
            btn = btns.nth(i)
            if not await btn.is_visible(timeout=200) or not await btn.is_enabled():
                continue
            txt = ((await btn.inner_text()) or "").strip()
            aria = ((await btn.get_attribute("aria-label")) or "").strip()
            if name_pattern.match(txt) or name_pattern.match(aria):
                return btn
    except Exception:
        pass
    return None


async def has_submit_button(page) -> bool:
    dialog = get_active_dialog(page)
    if await dialog.count() == 0:
        return False
    return (await _find_dialog_button(dialog, _SUBMIT_NAME)) is not None


async def has_next_or_review_button(page) -> bool:
    dialog = get_active_dialog(page)
    if await dialog.count() == 0:
        return False
    return (await _find_dialog_button(dialog, _NEXT_OR_REVIEW_NAME)) is not None


async def click_next_or_review(page) -> bool:
    dialog = get_active_dialog(page)
    if await dialog.count() == 0:
        return False
    button = await _find_dialog_button(dialog, _NEXT_OR_REVIEW_NAME)
    if button is None:
        return False
    try:
        btn_text = ((await button.inner_text()) or (await button.get_attribute("aria-label")) or "Next").strip()
        await button.scroll_into_view_if_needed(timeout=2000)
        await human_delay(0.6, 1.4)
        await button.click(timeout=5000)
        print(f"✅ LinkedIn AutoAI: Clicked '{btn_text}'.")
        return True
    except Exception as e:
        print(f"⚠️ LinkedIn AutoAI: Could not click Next/Review: {e}")
        return False


async def click_submit(page) -> bool:
    dialog = get_active_dialog(page)
    if await dialog.count() == 0:
        return False

    # Uncheck "Follow company" if present and checked
    try:
        follow_cb = dialog.locator("input#follow-company-checkbox, input[type='checkbox'][id*='follow']").first
        if await follow_cb.count() > 0 and await follow_cb.is_checked():
            cb_id = await follow_cb.get_attribute("id")
            if cb_id:
                lbl = dialog.locator(f"label[for='{cb_id}']").first
                if await lbl.count() > 0:
                    await lbl.click()
                else:
                    await follow_cb.uncheck(force=True)
            else:
                await follow_cb.uncheck(force=True)
            await human_delay(0.4, 0.8)
    except Exception:
        pass

    submit_btn = await _find_dialog_button(dialog, _SUBMIT_NAME)
    if submit_btn is None:
        print("⚠️ LinkedIn AutoAI: Submit button not found or disabled.")
        return False

    try:
        await submit_btn.scroll_into_view_if_needed(timeout=2000)
        await human_delay(0.9, 1.8)
        await submit_btn.click(timeout=6000)
        await human_delay(1.8, 2.8)

        # Confirm submission actually succeeded (dialog closed or shows "Application sent")
        if not await has_submit_button(page):
            print("✅ LinkedIn AutoAI: Application submitted!")
            return True

        try:
            body_txt = (await page.locator("body").inner_text(timeout=1000)).lower()
            if "application sent" in body_txt or "your application was sent" in body_txt:
                print("✅ LinkedIn AutoAI: Application submitted!")
                return True
        except Exception:
            pass
        print("⚠️ LinkedIn AutoAI: Clicked Submit, but Submit button is still visible.")
        return False
    except Exception as e:
        print(f"⚠️ LinkedIn AutoAI: Submit click failed: {e}")
        return False


async def close_modal(page) -> None:
    dialog = get_active_dialog(page)
    for sel in DISMISS_SELECTORS:
        btn = dialog.locator(sel).first if await dialog.count() > 0 else page.locator(sel).first
        try:
            if await btn.count() > 0 and await btn.is_visible(timeout=1000):
                await btn.click(force=True)
                await human_delay(0.6, 1.2)
                break
        except Exception:
            continue

    # Handle "Discard application?" confirmation dialog if closing an incomplete form
    try:
        discard = page.get_by_role("button", name=re.compile(r"^discard$", re.IGNORECASE)).first
        if await discard.count() > 0 and await discard.is_visible(timeout=700):
            await discard.click()
            await human_delay(0.5, 1.0)
    except Exception:
        pass

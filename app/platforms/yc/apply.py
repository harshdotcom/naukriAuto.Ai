"""Submit one Work at a Startup application: open the job, press Apply, write the note to founders, send.

Conservative by design: it submits only when the form is exactly "a message box + a send button". Anything
else (extra questions, uploads, an unexpected page) is left untouched and saved for you to finish by hand.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.human import human_delay
from app.platforms.yc.jobs import JobDetail

_APPLY_NAME = re.compile(r"^\s*apply(\s+(now|to\s+.*))?\s*$", re.I)
_SEND_NAME = re.compile(r"^\s*(send|submit|apply)(\s+(application|message|now|to\s+.*))?\s*$", re.I)
_ALREADY = re.compile(r"\b(you('ve| have)? applied|applied on|application (sent|submitted)|already applied)\b", re.I)
# Strong phrases only: a bare "applied" also appears in titles like "Applied AI Engineer".
_DONE = re.compile(r"\b(application (sent|submitted)|message sent|thanks for applying|you('ve| have)? applied)\b", re.I)


@dataclass
class ApplyResult:
    status: str  # applied | external_portal | failed
    reason: str = ""


async def _visible(locator) -> bool:
    try:
        return await locator.count() > 0 and await locator.first.is_visible()
    except Exception:
        return False


async def _first_visible(locator):
    try:
        n = await locator.count()
    except Exception:
        return None
    for i in range(min(n, 20)):
        el = locator.nth(i)
        try:
            if await el.is_visible() and await el.is_enabled():
                return el
        except Exception:
            continue
    return None


async def _form_scope(page):
    """The open dialog if there is one, otherwise the page."""
    for sel in ('[role="dialog"]', '[aria-modal="true"]', ".ReactModal__Content", "form:has(textarea)"):
        loc = page.locator(sel)
        if await _visible(loc):
            return loc.last
    return page


async def _extra_fields(scope, note_box) -> list[str]:
    """Visible, editable fields other than the note box — usually custom questions."""
    found: list[str] = []
    fields = scope.locator('textarea, input:not([type="hidden"]):not([type="submit"]):not([type="button"]), select')
    n = await fields.count()
    for i in range(min(n, 40)):
        el = fields.nth(i)
        try:
            if not await el.is_visible() or not await el.is_editable():
                continue
            if await el.evaluate("(a, b) => a === b", await note_box.element_handle()):
                continue
            kind = (await el.get_attribute("type") or "").lower()
            if kind in ("checkbox", "radio", "search"):
                continue
            label = (await el.get_attribute("aria-label")) or (await el.get_attribute("placeholder")) or (await el.get_attribute("name")) or kind or "field"
            found.append(label.strip()[:60])
        except Exception:
            continue
    return found


async def apply_to_job(page, job: JobDetail, note: str) -> ApplyResult:
    await page.goto(job.url, wait_until="domcontentloaded", timeout=60000)
    await human_delay(2.0, 3.5)

    apply_btn = await _first_visible(page.get_by_role("button", name=_APPLY_NAME))
    if apply_btn is None:
        apply_btn = await _first_visible(page.get_by_role("link", name=_APPLY_NAME))
    if apply_btn is None:
        body = await page.locator("body").inner_text()
        if _ALREADY.search(body):
            return ApplyResult("applied", "Already applied on Work at a Startup")
        return ApplyResult("failed", "Apply button not found on the job page")

    await apply_btn.scroll_into_view_if_needed(timeout=5000)
    await apply_btn.click(timeout=8000)
    await human_delay(2.0, 3.0)

    scope = await _form_scope(page)
    note_box = await _first_visible(scope.locator("textarea"))
    if note_box is None:
        return ApplyResult("external_portal", "YC opened an application form the bot doesn't recognise — finish it on workatastartup.com")

    extra = await _extra_fields(scope, note_box)
    if extra:
        await page.keyboard.press("Escape")
        return ApplyResult("external_portal", f"Has extra questions ({', '.join(extra[:4])}) — finish it on workatastartup.com")

    send_btn = await _first_visible(scope.get_by_role("button", name=_SEND_NAME))
    if send_btn is None:
        await page.keyboard.press("Escape")
        return ApplyResult("external_portal", "No send button found in the application form — finish it on workatastartup.com")

    await note_box.click()
    await note_box.fill(note)
    await human_delay(0.8, 1.5)
    if (await note_box.input_value()).strip() != note.strip():
        await page.keyboard.press("Escape")
        return ApplyResult("failed", "Could not type the note into the application form")

    await send_btn.click(timeout=8000)

    # Confirmed when the message box goes away or the page says the application went through.
    for _ in range(20):
        await page.wait_for_timeout(500)
        try:
            if not await note_box.is_visible():
                return ApplyResult("applied")
        except Exception:
            return ApplyResult("applied")
        try:
            if _DONE.search(await scope.inner_text()):
                return ApplyResult("applied")
        except Exception:
            pass
    return ApplyResult("failed", "Pressed send but couldn't confirm the application went through — check it on workatastartup.com")

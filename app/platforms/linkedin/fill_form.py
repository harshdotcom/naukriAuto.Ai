import re

from app.core.human import human_delay, human_typing
from app.platforms.linkedin.ai_helper import answer_linkedin_question
from app.platforms.linkedin.click_buttons import (
    click_next_or_review,
    click_submit,
    get_active_dialog,
    has_next_or_review_button,
    has_submit_button,
)
from app.platforms.linkedin.daily_limit import stop_if_daily_submission_limit_visible


async def _dialog_signature(dialog) -> str:
    """Return a compact fingerprint (page progress + visible text head) to detect stuck steps."""
    try:
        txt = " ".join((await dialog.inner_text(timeout=1500)).split())
        m = re.search(r"\b(\d+\s*/\s*\d+\s*pages?)\b", txt, re.IGNORECASE)
        page_mark = m.group(1) if m else ""
        return f"{page_mark}|{txt[:140]}"
    except Exception:
        return ""


async def _dialog_errors(dialog) -> list[str]:
    try:
        return await dialog.evaluate(
            """(root) => {
                const els = root.querySelectorAll('[role="alert"], .artdeco-inline-feedback--error, .fb-dash-form-element__error-field');
                return Array.from(els).map(e => (e.innerText || '').trim()).filter(Boolean).slice(0, 5);
            }"""
        )
    except Exception:
        return []


async def _question_for_element(dialog, el) -> str:
    try:
        el_id = await el.get_attribute("id") or ""
        if el_id:
            lbl = dialog.locator(f"label[for='{el_id}']").first
            if await lbl.count() > 0:
                txt = " ".join((await lbl.inner_text(timeout=800)).split())
                if txt:
                    return txt
        aria = (await el.get_attribute("aria-label") or "").strip()
        if aria:
            return aria
        placeholder = (await el.get_attribute("placeholder") or "").strip()
        if placeholder:
            return placeholder
    except Exception:
        pass
    return "Application question"


async def _fill_contact_fields(dialog, phone_number: str, default_location: str) -> None:
    if phone_number:
        phone_input = dialog.locator("input[type='tel'], input[id$='-phoneNumber-nationalNumber']").first
        try:
            if await phone_input.count() > 0 and await phone_input.is_visible(timeout=500):
                if not (await phone_input.input_value()).strip():
                    await phone_input.click()
                    await human_typing(phone_input, phone_number)
                    print(f"   Contact phone filled: {phone_number}")
        except Exception:
            pass

    if default_location:
        loc_input = dialog.locator("input[id$='-location-GEO-LOCATION'], input[aria-label*='City' i]").first
        try:
            if await loc_input.count() > 0 and await loc_input.is_visible(timeout=500):
                if not (await loc_input.input_value()).strip():
                    await loc_input.click()
                    await human_typing(loc_input, default_location)
                    await human_delay(1.5, 2.2)
                    await loc_input.press("ArrowDown")
                    await human_delay(0.3, 0.5)
                    await loc_input.press("Enter")
                    print(f"   Contact location filled: {default_location}")
        except Exception:
            pass


async def _fill_dynamic_questions(dialog, llm, prefer_yes_radio: bool = False) -> None:
    # 1. Text / number / textarea inputs inside the active dialog only
    inputs = dialog.locator("input[type='text'], input[type='number'], textarea")
    for i in range(await inputs.count()):
        el = inputs.nth(i)
        try:
            if not await el.is_visible(timeout=300):
                continue
            current_val = (await el.input_value()).strip()
            if current_val:
                continue
            el_id = (await el.get_attribute("id") or "").lower()
            el_type = (await el.get_attribute("type") or "").lower()
            q_text = await _question_for_element(dialog, el)
            is_num = (
                el_type == "number"
                or "numeric" in el_id
                or any(k in q_text.lower() for k in ("how many years", "years of experience", "notice period", "ctc", "salary"))
            )
            ans = await answer_linkedin_question(llm, None, q_text, is_numeric=is_num)
            await el.click()
            await el.fill("")
            await human_typing(el, ans)
            print(f"   Q: {q_text} -> {ans}")
        except Exception:
            continue

    # 2. Select dropdowns (skip email & country code when already filled)
    selects = dialog.locator("select")
    for i in range(await selects.count()):
        sel = selects.nth(i)
        try:
            if not await sel.is_visible(timeout=300):
                continue
            current_val = (await sel.input_value()).strip()
            if current_val and current_val.lower() not in {"select an option", ""}:
                continue
            q_text = await _question_for_element(dialog, sel)
            options_loc = sel.locator("option")
            opts = []
            for j in range(await options_loc.count()):
                txt = (await options_loc.nth(j).inner_text()).strip()
                if txt and txt.lower() != "select an option":
                    opts.append(txt)
            if not opts:
                continue
            ans = await answer_linkedin_question(llm, opts, q_text, is_numeric=False)
            try:
                await sel.select_option(label=ans)
                print(f"   Q: {q_text} -> {ans}")
            except Exception:
                matched = next((o for o in opts if ans.lower() in o.lower() or o.lower() in ans.lower()), None)
                if matched:
                    await sel.select_option(label=matched)
                    print(f"   Q: {q_text} -> {matched}")
                else:
                    await sel.select_option(index=1)
                    fallback = (await options_loc.nth(1).inner_text()).strip()
                    print(f"   Q: {q_text} -> {fallback} (fallback)")
        except Exception:
            continue

    # 3. Radio fieldsets (skip resume selector fieldsets where a radio is already checked)
    fieldsets = dialog.locator("fieldset")
    for i in range(await fieldsets.count()):
        fs = fieldsets.nth(i)
        try:
            if not await fs.is_visible(timeout=300):
                continue
            if await fs.locator("input[type='radio']:checked").count() > 0:
                continue
            radios = fs.locator("input[type='radio']")
            if await radios.count() == 0:
                continue

            legend = fs.locator("legend, span[data-test-form-builder-radio-button-form-component__title]").first
            q_text = " ".join((await legend.inner_text()).split()) if await legend.count() > 0 else "Choice question"
            labels = fs.locator("label")
            opt_count = await labels.count()
            if opt_count == 0:
                continue
            opts = [(await labels.nth(j).inner_text()).strip() for j in range(opt_count)]
            if not any(opts):
                continue

            if prefer_yes_radio:
                yes_idx = next((idx for idx, o in enumerate(opts) if o.lower() in {"yes", "true"}), None)
                if yes_idx is not None:
                    await labels.nth(yes_idx).click()
                    print(f"   Q: {q_text} -> {opts[yes_idx]}")
                    await human_delay(0.3, 0.7)
                    continue

            ans = await answer_linkedin_question(llm, [o for o in opts if o], q_text, is_numeric=False)
            matched_idx = next(
                (idx for idx, o in enumerate(opts) if o and (o.lower() == ans.lower() or ans.lower() in o.lower())),
                0,
            )
            await labels.nth(matched_idx).click()
            print(f"   Q: {q_text} -> {opts[matched_idx]}")
            await human_delay(0.3, 0.7)
        except Exception:
            continue


async def fill_easy_apply_form(page, llm, phone_number: str = "", default_location: str = "") -> bool:
    print("🤖 LinkedIn AutoAI: Filling Easy Apply form...")
    last_sig = ""
    stuck_repeats = 0

    for step in range(12):
        await stop_if_daily_submission_limit_visible(page)
        await human_delay(0.9, 1.6)
        await stop_if_daily_submission_limit_visible(page)

        dialog = get_active_dialog(page)
        if await dialog.count() == 0:
            print("⚠️ LinkedIn AutoAI: Easy Apply dialog closed unexpectedly.")
            return False

        sig = await _dialog_signature(dialog)
        lower_sig = sig.lower()
        print(f"   Step {step + 1}: {sig[:90]}")

        # 1. Final Review / Submit step
        if await has_submit_button(page):
            submitted = await click_submit(page)
            await stop_if_daily_submission_limit_visible(page)
            return submitted

        # 2. Avoid looping forever on an unfixable validation step
        if sig and sig == last_sig:
            stuck_repeats += 1
            errors = await _dialog_errors(dialog)
            if errors:
                print(f"⚠️ LinkedIn AutoAI: Validation error(s) blocking progress: {errors}")
            if stuck_repeats >= 2:
                print("⚠️ LinkedIn AutoAI: Form step did not advance after retry — skipping this job safely.")
                return False
        else:
            stuck_repeats = 0
        last_sig = sig

        # 3. Classify step cleanly using the active dialog text
        is_resume_step = "select or upload a resume" in lower_sig or "be sure to include an updated resume" in lower_sig
        is_work_exp_step = "add work experience" in lower_sig or ("work experience" in lower_sig and "your title" in lower_sig)
        is_education_step = "add education" in lower_sig or ("education" in lower_sig and "school" in lower_sig)
        is_contact_step = "contact info" in lower_sig or "mobile phone number" in lower_sig
        is_work_auth_step = "work authorization" in lower_sig or "sponsorship" in lower_sig

        if is_contact_step:
            await _fill_contact_fields(dialog, phone_number, default_location)
        elif is_resume_step:
            # Latest uploaded resume is already pre-selected — proceed straight to Next
            pass
        elif is_work_exp_step or is_education_step:
            # Do NOT blindly fill inline Work Experience / Education edit cards unless blocked by errors
            errors = await _dialog_errors(dialog)
            if errors:
                print(f"⚠️ LinkedIn AutoAI: Work experience/education has required empty fields: {errors}")
        else:
            await _fill_dynamic_questions(dialog, llm, prefer_yes_radio=is_work_auth_step)

        if await has_next_or_review_button(page):
            await click_next_or_review(page)
            continue

        if await has_submit_button(page):
            submitted = await click_submit(page)
            await stop_if_daily_submission_limit_visible(page)
            return submitted

        print("⚠️ LinkedIn AutoAI: No Next/Review/Submit button visible inside Easy Apply dialog.")
        return False

    print("⚠️ LinkedIn AutoAI: Reached max steps without submitting.")
    return False

from app.platforms.linkedin.ai_helper import answer_linkedin_question
from app.platforms.linkedin.click_buttons import NEXT_OR_REVIEW_SELECTOR, SUBMIT_SELECTOR, click_next_or_review, click_submit
from app.platforms.linkedin.daily_limit import stop_if_daily_submission_limit_visible
from app.core.human import human_delay, human_typing


async def _fill_dynamic_questions(page, llm, prefer_yes_radio: bool = False) -> None:
    # 1. Text inputs
    text_inputs = page.locator("input.artdeco-text-input--input[type='text']")
    for i in range(await text_inputs.count()):
        el = text_inputs.nth(i)
        if not await el.is_visible():
            continue
        if (await el.input_value()).strip():
            continue
        el_id = await el.get_attribute("id") or ""
        q_text = "Application question"
        if el_id:
            lbl = page.locator(f"label[for='{el_id}']")
            if await lbl.count() > 0:
                q_text = " ".join((await lbl.first.inner_text()).split())
        is_num = "numeric" in el_id.lower()
        ans = await answer_linkedin_question(llm, None, q_text, is_numeric=is_num)
        await el.click()
        await human_typing(el, ans)
        print(f"   Q: {q_text} -> {ans}")

    # 2. Select dropdowns
    selects = page.locator("select.fb-dash-form-element__select-dropdown")
    for i in range(await selects.count()):
        sel = selects.nth(i)
        if not await sel.is_visible():
            continue
        current_val = (await sel.input_value()).strip()
        if current_val and current_val.lower() not in {"select an option", ""}:
            continue
        sel_id = await sel.get_attribute("id") or ""
        q_text = "Select question"
        if sel_id:
            lbl = page.locator(f"label[for='{sel_id}']")
            if await lbl.count() > 0:
                q_text = " ".join((await lbl.first.inner_text()).split())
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
            await sel.select_option(index=1)
            fallback = (await options_loc.nth(1).inner_text()).strip()
            print(f"   Q: {q_text} -> {fallback} (fallback)")

    # 3. Radio fieldsets
    fieldsets = page.locator("fieldset[data-test-form-builder-radio-button-form-component='true']")
    for i in range(await fieldsets.count()):
        fs = fieldsets.nth(i)
        if not await fs.is_visible():
            continue
        if await fs.locator("input[type='radio']:checked").count() > 0:
            continue
        title_el = fs.locator("span[data-test-form-builder-radio-button-form-component__title]")
        q_text = " ".join((await title_el.first.inner_text()).split()) if await title_el.count() > 0 else "Choice question"
        labels = fs.locator("label[data-test-text-selectable-option__label]")
        opt_count = await labels.count()
        if opt_count == 0:
            continue
        if prefer_yes_radio:
            yes_lbl = fs.locator("label:has-text('Yes')").first
            if await yes_lbl.count() > 0:
                await yes_lbl.click()
                print(f"   Q: {q_text} -> Yes")
                await human_delay(0.4, 0.9)
                continue
        opts = [(await labels.nth(j).inner_text()).strip() for j in range(opt_count)]
        ans = await answer_linkedin_question(llm, opts, q_text, is_numeric=False)
        matched_idx = next((idx for idx, o in enumerate(opts) if o.lower() == ans.lower()), 0)
        await labels.nth(matched_idx).click()
        print(f"   Q: {q_text} -> {opts[matched_idx]}")
        await human_delay(0.4, 0.9)


async def fill_easy_apply_form(page, llm, phone_number: str = "", default_location: str = "") -> bool:
    print("🤖 LinkedIn AutoAI: Filling Easy Apply form...")
    for step in range(15):
        await stop_if_daily_submission_limit_visible(page)
        await human_delay(1.0, 1.8)
        await stop_if_daily_submission_limit_visible(page)

        if await page.locator(SUBMIT_SELECTOR).count() > 0:
            submitted = await click_submit(page)
            await stop_if_daily_submission_limit_visible(page)
            return submitted

        # Contact info / Phone
        if await page.locator("h3:has-text('Contact info'):visible").count() > 0 or await page.locator('input[id$="-phoneNumber-nationalNumber"]:visible').count() > 0:
            if phone_number:
                phone_input = page.locator('input[id$="-phoneNumber-nationalNumber"]:visible').first
                if await phone_input.count() > 0 and not (await phone_input.input_value()).strip():
                    await phone_input.click()
                    await human_typing(phone_input, phone_number)
            if default_location:
                loc_input = page.locator('input[id$="-location-GEO-LOCATION"]:visible').first
                if await loc_input.count() > 0 and not (await loc_input.input_value()).strip():
                    await loc_input.click()
                    await human_typing(loc_input, default_location)
                    await human_delay(1.8, 2.6)
                    await loc_input.press("ArrowDown")
                    await human_delay(0.3, 0.6)
                    await loc_input.press("Enter")
            if await click_next_or_review(page):
                continue

        # Resume step
        if await page.locator("span:has-text('Be sure to include an updated resume'):visible").count() > 0:
            if await click_next_or_review(page):
                continue

        # Work authorization
        if await page.locator("h3:has-text('Work authorization'):visible").count() > 0:
            await _fill_dynamic_questions(page, llm, prefer_yes_radio=True)
            if await click_next_or_review(page):
                continue

        # Additional questions / Work experience
        if (
            await page.locator("h3:has-text('Additional Questions'):visible").count() > 0
            or await page.locator("h3:has-text('Work experience'):visible").count() > 0
        ):
            await _fill_dynamic_questions(page, llm, prefer_yes_radio=False)
            if await click_next_or_review(page):
                continue

        # Generic fallback: fill any visible required inputs/selects/radios then click Next/Review
        if await page.locator(NEXT_OR_REVIEW_SELECTOR).count() > 0:
            await _fill_dynamic_questions(page, llm, prefer_yes_radio=False)
            if await click_next_or_review(page):
                continue
        else:
            print("⚠️ LinkedIn AutoAI: No Next/Review/Submit button visible — exiting form.")
            break

    print("⚠️ LinkedIn AutoAI: Form did not reach Submit.")
    return False

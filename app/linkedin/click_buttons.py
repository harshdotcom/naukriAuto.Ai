from app.utils.human import human_delay

NEXT_OR_REVIEW_SELECTOR = (
    "button[aria-label='Continue to next step']:visible, "
    "button[aria-label='Review your application']:visible"
)
SUBMIT_SELECTOR = "button[aria-label='Submit application']:visible"
DISMISS_SELECTOR = (
    "button[data-test-modal-close-btn]:visible, "
    "button[aria-label='Dismiss']:visible, "
    "button.artdeco-modal__dismiss:visible, "
    "button:has(svg[data-test-icon='close-medium']):visible"
)


async def click_next_or_review(page) -> bool:
    try:
        button = page.locator(NEXT_OR_REVIEW_SELECTOR).first
        await button.wait_for(state="visible", timeout=3000)
        btn_text = (await button.inner_text()).strip()
        await human_delay(0.8, 2.0)
        await button.click()
        print(f"✅ LinkedIn AutoAI: Clicked '{btn_text}'.")
        return True
    except Exception:
        return False


async def click_submit(page) -> bool:
    try:
        submit_btn = page.locator(SUBMIT_SELECTOR).first
        await submit_btn.wait_for(state="visible", timeout=3000)

        follow_checkbox = page.locator("input#follow-company-checkbox")
        if await follow_checkbox.count() > 0 and await follow_checkbox.first.is_visible():
            if await follow_checkbox.first.is_checked():
                follow_label = page.locator("label[for='follow-company-checkbox']").first
                if await follow_label.count() > 0:
                    await follow_label.click()
                else:
                    await follow_checkbox.first.click()
                await human_delay(0.4, 0.8)

        await human_delay(1.0, 2.2)
        await submit_btn.click()
        print("✅ LinkedIn AutoAI: Application submitted!")
        return True
    except Exception as e:
        print(f"⚠️ LinkedIn AutoAI: Could not click Submit: {e}")
        return False


async def close_modal(page) -> None:
    try:
        dismiss_btn = page.locator(DISMISS_SELECTOR).first
        await dismiss_btn.wait_for(state="visible", timeout=4000)
        await dismiss_btn.click(force=True)
        await human_delay(0.8, 1.5)
    except Exception:
        pass
    # Handle "Discard application?" confirmation if closing an incomplete modal
    try:
        discard = page.locator("button[data-control-name='discard_application_confirm_btn']:visible, button:has-text('Discard'):visible").first
        if await discard.count() > 0 and await discard.is_visible(timeout=500):
            await discard.click()
            await human_delay(0.5, 1.0)
    except Exception:
        pass

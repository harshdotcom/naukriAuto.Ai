"""Answers Naukri's recruiter chatbot questionnaire after a batch apply.

Flow per question: read the bot's latest message → collect options (if any) →
look up a remembered answer → otherwise ask the LLM and remember it → type or
click the answer → submit.
"""

import asyncio
import random
import sys
from typing import Any

from playwright.async_api import Locator, Page

from app.ai import answer_cache
from app.ai.answer import generate_answer
from app.core.human import human_delay, human_mouse_move, human_typing
from app.platforms.naukri.report import record_qa

CHAT_CONTAINER = ".chatbot_MessageContainer"
BOT_MESSAGE = ".botItem .botMsg span"
TEXT_INPUT = '.textArea[contenteditable="true"]'
OPTION_ELEMENTS = '.ssrc__label, label, button, .chip, [role="button"]'
SAVE_BUTTON = ".send:not(.disabled) .sendMsg"


async def answer_questionnaire(page: Page, llm: Any, resume: str, system_prompt: str, human_prompt: str) -> None:
    if not llm:
        return
    try:
        chat = page.locator(CHAT_CONTAINER)
        await chat.wait_for(state="visible", timeout=8000)
        print("🚨 Naukri AutoAI: Questionnaire detected! Analyzing...")

        while await chat.is_visible():
            await asyncio.sleep(random.uniform(2.0, 3.5))
            question = await _latest_question(page)
            if question is None:
                continue

            input_box = page.locator(TEXT_INPUT)
            is_text = await input_box.is_visible()
            options = [] if is_text else await _available_options(chat)

            print("🧠 Naukri AutoAI: Thinking...")
            answer = answer_cache.find(question, options)
            if answer is None:
                answer = await generate_answer(llm, system_prompt, human_prompt, resume, question, options)
                answer_cache.save(question, options, answer)
            print(f"✅ Naukri AutoAI Answer: {answer}")
            record_qa(question, options, answer)

            if is_text:
                await _type_answer(page, input_box, answer)
            elif options:
                await _click_option(page, chat, options, answer)
            await _submit(page)

        print("✅ Naukri AutoAI: Questionnaire Closed.")
    except Exception as e:
        print(f"🤖 Naukri AutoAI Error in questionnaire: {e!r}")


async def _latest_question(page: Page) -> str | None:
    messages = page.locator(BOT_MESSAGE)
    count = await messages.count()
    return await messages.nth(count - 1).inner_text() if count else None


async def _available_options(chat: Locator) -> list[str]:
    options: list[str] = []
    elements = chat.locator(OPTION_ELEMENTS)
    for i in range(await elements.count()):
        el = elements.nth(i)
        text = await el.inner_text() or await el.get_attribute("value")
        if text and 0 < len(text.strip()) < 50:
            options.append(text.strip())
    options = list(dict.fromkeys(options))[-10:]  # de-duplicate, keep the most recent
    if options:
        print(f"🔘 Options detected: {options}")
    return options


async def _type_answer(page: Page, input_box: Locator, answer: str) -> None:
    await input_box.click()
    await page.keyboard.press("Meta+A" if sys.platform == "darwin" else "Control+A")
    await page.keyboard.press("Backspace")
    await human_typing(page.keyboard, answer)
    await human_delay(1, 2)


async def _click_option(page: Page, chat: Locator, options: list[str], answer: str) -> None:
    matched = next((opt for opt in options if opt.lower() in answer.lower()), None)
    if not matched:
        await chat.get_by_text(answer).last.click(force=True)
        return
    target = chat.get_by_text(matched, exact=True).last
    await human_mouse_move(page)
    await target.click(force=True)
    # Hidden radio inputs must be checked too, otherwise Save stays disabled.
    radio_id = await target.get_attribute("for")
    if radio_id:
        try:
            await page.locator(f"#{radio_id}").check(force=True)
        except Exception:
            pass


async def _submit(page: Page) -> None:
    save_btn = page.locator(SAVE_BUTTON)
    if await save_btn.is_visible():
        await save_btn.click()
        print("👆 Naukri AutoAI: Clicked Save.")
        await human_delay(1, 2)
    else:
        await page.keyboard.press("Enter")

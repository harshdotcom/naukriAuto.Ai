DAILY_SUBMISSION_LIMIT_TEXT = (
    "We limit daily submissions to maintain quality and prevent bots"
)


class DailySubmissionLimitReached(Exception):
    """Raised when LinkedIn blocks additional Easy Apply submissions for the day."""


async def is_daily_submission_limit_visible(page) -> bool:
    try:
        body_text = await page.locator("body").inner_text(timeout=1000)
    except Exception:
        return False

    normalized = " ".join(body_text.split())
    return DAILY_SUBMISSION_LIMIT_TEXT in normalized


async def stop_if_daily_submission_limit_visible(page) -> None:
    if await is_daily_submission_limit_visible(page):
        raise DailySubmissionLimitReached(
            "LinkedIn daily application limit reached. Stopping cleanly for today."
        )

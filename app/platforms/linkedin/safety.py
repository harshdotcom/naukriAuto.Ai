import asyncio
import random

from app.database.applications_db import get_stats

_CHECKPOINT_URL_PARTS = ("/checkpoint/", "/challenge/", "/uas/login-challenge")
_CHECKPOINT_TEXT_MARKERS = (
    "security verification",
    "let's do a quick security check",
    "unusual activity",
    "your account has been restricted",
    "verify your identity",
    "too many requests",
)


class SecurityCheckpointDetected(Exception):
    """Raised when LinkedIn shows a security challenge, CAPTCHA, or account warning."""


async def check_for_security_checkpoint(page) -> None:
    """Detect LinkedIn security checkpoints/warnings and stop immediately (never bypass)."""
    url = (page.url or "").lower()
    if any(part in url for part in _CHECKPOINT_URL_PARTS):
        raise SecurityCheckpointDetected(
            f"LinkedIn security checkpoint detected ({page.url}). "
            "Stopping immediately — please resolve it manually in your browser before running again."
        )

    try:
        body_text = " ".join((await page.locator("body").inner_text(timeout=1200)).split()).lower()
        for marker in _CHECKPOINT_TEXT_MARKERS:
            if marker in body_text:
                raise SecurityCheckpointDetected(
                    f"LinkedIn warning detected ('{marker}'). "
                    "Stopping immediately to protect your account."
                )
    except SecurityCheckpointDetected:
        raise
    except Exception:
        pass


async def random_pause(min_sec: float, max_sec: float, label: str = "") -> None:
    delay = random.uniform(min_sec, max_sec)
    if label:
        print(f"⏳ LinkedIn AutoAI: {label} ({delay:.0f}s)...")
    await asyncio.sleep(delay)


async def natural_read_job(page) -> None:
    """Scroll slightly through the job description pane at a human reading pace."""
    panes = page.locator(
        ".jobs-search__job-details--container:visible, "
        ".jobs-details__main-content:visible, "
        ".scaffold-layout__detail:visible"
    )
    if await panes.count() > 0:
        for _ in range(random.randint(1, 3)):
            try:
                await panes.first.evaluate(f"(el) => el.scrollBy(0, {random.randint(180, 420)})")
            except Exception:
                break
            await asyncio.sleep(random.uniform(0.9, 2.1))
        try:
            await panes.first.evaluate("(el) => el.scrollTo(0, 0)")
        except Exception:
            pass
    await asyncio.sleep(random.uniform(1.5, 3.2))


async def maybe_take_batch_break(processed_count: int, every_n: int = 10) -> None:
    """Take a calm cooldown break every N processed jobs to avoid burst traffic."""
    if processed_count > 0 and processed_count % every_n == 0:
        await random_pause(45, 75, label=f"Cooldown break after {processed_count} jobs")


def get_linkedin_easy_applied_today() -> int:
    stats = get_stats(platform="linkedin")
    return int(stats.get("applied_today") or 0)

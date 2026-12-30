"""LinkedIn hiring posts → email drafts.

For each search in Settings → LinkedIn hiring posts, the bot opens LinkedIn's post search, scrolls
through recent posts, expands them, and pulls out email addresses. Each new post goes to the AI with
your resume; hiring posts get a ready-to-send email (recipient, subject, body) saved to the
dashboard's Post Outreach tab, where one click opens it in Gmail. Nothing is ever sent by the bot.
"""

from __future__ import annotations

from playwright.async_api import async_playwright

from app.ai.llm import init_llm
from app.core import settings
from app.core.browser import open_browser
from app.database.applications_db import init_db
from app.database.outreach_db import has_post, save_outreach
from app.platforms.linkedin.config import SESSION_DIR, get_linkedin_config
from app.platforms.linkedin.login import handle_linkedin_login
from app.platforms.linkedin.safety import SecurityCheckpointDetected, check_for_security_checkpoint, random_pause
from app.platforms.linkedin_posts.scraper import build_search_url, expand_posts, read_visible_posts, scroll_for_more
from app.platforms.linkedin_posts.writer import draft_email
from app.services.profile import get_resume

MAX_SCROLLS_PER_SEARCH = 30
MAX_IDLE_SCROLLS = 4  # stop a search after this many scrolls that surface no new post


def get_posts_config() -> dict:
    settings.reload()
    return {
        "searches": settings.get_lines("LINKEDIN_POSTS_KEYWORDS"),
        "date_posted": settings.get_str("LINKEDIN_POSTS_DATE"),
        "max_posts": settings.get_int("LINKEDIN_POSTS_MAX"),
        "min_match": settings.get_int("LINKEDIN_POSTS_MIN_MATCH"),
        "require_email": settings.get_bool("LINKEDIN_POSTS_REQUIRE_EMAIL"),
        "signature": settings.get_str("OUTREACH_SIGNATURE"),
    }


def _short(text: str, n: int = 60) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


async def run_linkedin_posts_bot(max_posts: int | None = None) -> dict:
    cfg = get_posts_config()
    li = get_linkedin_config()
    counts = {"drafted": 0, "low_match": 0, "not_hiring": 0, "no_email": 0, "already_seen": 0, "ai_failed": 0}

    def summary(ok: bool = True, **extra) -> dict:
        return {"ok": ok, **counts, **extra}

    if not cfg["searches"]:
        print("❌ LinkedIn Posts: No post searches set (Settings → LinkedIn hiring posts).")
        return summary(False, error="No post searches set.")
    resume = get_resume().strip()
    if not resume:
        print("❌ LinkedIn Posts: Your resume is empty (Settings → Profile). The AI needs it to write emails.")
        return summary(False, error="Resume is empty.")
    llm = init_llm()
    if llm is None:
        return summary(False, error="AI engine unavailable (Settings → AI engine).")

    init_db()
    cap = max(1, max_posts or cfg["max_posts"])
    processed = 0  # posts sent to the AI this run
    seen_this_run: set[str] = set()
    print(
        f"🌐 LinkedIn Posts: {len(cfg['searches'])} search(es) | posted within {cfg['date_posted']} | "
        f"up to {cap} new posts | min match {cfg['min_match']} | "
        f"{'only posts with an email' if cfg['require_email'] else 'posts with or without an email'}"
    )

    async with async_playwright() as p, open_browser(
        p, "linkedin", viewport={"width": 1366, "height": 900}, chromium_profile_dir=SESSION_DIR,
    ) as page:
        try:
            if not await handle_linkedin_login(page, li["email"], li["password"]):
                return summary(False, error="LinkedIn login failed or timed out.")

            for query in cfg["searches"]:
                if processed >= cap:
                    break
                url = build_search_url(query, cfg["date_posted"])
                print(f"\n🔎 LinkedIn Posts: Searching posts for \"{query}\"")
                await page.goto(url, wait_until="domcontentloaded", timeout=60000)
                await random_pause(3.5, 6.0)
                await check_for_security_checkpoint(page)

                idle_scrolls = 0
                for _ in range(MAX_SCROLLS_PER_SEARCH):
                    if processed >= cap or idle_scrolls >= MAX_IDLE_SCROLLS:
                        break
                    await expand_posts(page)
                    posts = await read_visible_posts(page)
                    new_posts = [p_ for p_ in posts if p_["post_key"] not in seen_this_run]
                    idle_scrolls = 0 if new_posts else idle_scrolls + 1

                    for post in new_posts:
                        if processed >= cap:
                            break
                        seen_this_run.add(post["post_key"])
                        who = post["author_name"] or "Unknown poster"

                        if has_post(post["post_key"]):
                            counts["already_seen"] += 1
                            continue
                        if cfg["require_email"] and not post["emails"]:
                            counts["no_email"] += 1
                            continue

                        processed += 1
                        verdict = await draft_email(llm, resume, post, cfg["signature"], cfg["min_match"])
                        if verdict is None:
                            counts["ai_failed"] += 1
                            continue

                        if not verdict["is_hiring_post"]:
                            status = "skipped"
                            counts["not_hiring"] += 1
                            print(f"⏭️ LinkedIn Posts: Not a hiring post — {who}: {_short(post['post_text'])}")
                        elif not verdict["draft_ok"]:
                            status = "low_match"
                            counts["low_match"] += 1
                            print(
                                f"🟡 LinkedIn Posts: Low match ({verdict['fit_score']}), not drafted — "
                                f"{verdict['role'] or 'role'} @ {verdict['company'] or who}: {verdict['fit_reason']}"
                            )
                        else:
                            status = "draft"
                            counts["drafted"] += 1
                            print(
                                f"✅ LinkedIn Posts: Drafted ({verdict['fit_score']}/100) → "
                                f"{verdict['to_email'] or 'no email'} | {verdict['subject']}"
                            )

                        save_outreach({
                            **{k: post[k] for k in ("post_key", "post_url", "author_name", "author_headline", "author_url", "post_text")},
                            **{k: verdict[k] for k in ("company", "role", "to_email", "other_emails", "subject", "body", "fit_score", "fit_reason")},
                            "search_query": query,
                            "status": status,
                        })

                    await check_for_security_checkpoint(page)
                    await scroll_for_more(page)

                if processed < cap:
                    await random_pause(5, 10, label="Moving to next search")
        except SecurityCheckpointDetected as e:
            print(f"🛑 LinkedIn Posts: {e}")
            return summary(checkpoint_detected=True)

    print("\n📋 LinkedIn Posts: Run Summary")
    print("=" * 48)
    print(f"Emails drafted (good match):  {counts['drafted']}")
    print(f"Low match, not drafted:       {counts['low_match']}")
    print(f"Not hiring posts:             {counts['not_hiring']}")
    print(f"Skipped, no email in post:    {counts['no_email']}")
    print(f"Already seen in earlier runs: {counts['already_seen']}")
    if counts["ai_failed"]:
        print(f"AI errors:                    {counts['ai_failed']}")
    print("Open the dashboard → Post Outreach to review and send.")
    print("=" * 48)
    return summary()

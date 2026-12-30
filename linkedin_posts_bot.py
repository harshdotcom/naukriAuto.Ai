"""Draft application emails from LinkedIn hiring posts. Usually launched from the dashboard.

Nothing is sent: drafts appear in the dashboard's Post Outreach tab with an "Open in Gmail" button.
"""

import argparse
import asyncio

from app.core.console import force_utf8_output

force_utf8_output()

from app.core.browser import BrowserUnavailable  # noqa: E402
from app.platforms.linkedin_posts.runner import run_linkedin_posts_bot  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Find LinkedIn hiring posts and draft application emails from your resume.")
    parser.add_argument("--max", type=int, default=None, help="New posts to draft this run (default: LINKEDIN_POSTS_MAX).")
    args = parser.parse_args()

    try:
        result = asyncio.run(run_linkedin_posts_bot(max_posts=args.max))
    except BrowserUnavailable as e:
        print(f"❌ LinkedIn Posts: {e}")
        return 1
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())

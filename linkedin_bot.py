"""Run the LinkedIn bot (Easy Apply + curate company-site jobs). Usually launched from the dashboard."""

import argparse
import asyncio

from app.core.console import force_utf8_output

force_utf8_output()

from app.core.browser import BrowserUnavailable  # noqa: E402
from app.platforms.linkedin.runner import run_linkedin_bot  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the LinkedIn bot in mixed mode (Easy Apply + curate company-site jobs).")
    parser.add_argument("--max", type=int, default=None, help="Total jobs to process (default: LINKEDIN_MAX_APPS).")
    parser.add_argument("--easy-only", action="store_true", help="Only Easy Apply jobs; skip curating company-site jobs.")
    parser.add_argument("--dry-run", action="store_true", help="Scrape jobs, portal links and hiring team without submitting.")
    args = parser.parse_args()

    try:
        result = asyncio.run(run_linkedin_bot(max_applications=args.max, dry_run=args.dry_run, easy_only=args.easy_only))
    except BrowserUnavailable as e:
        print(f"❌ LinkedIn AutoAI: {e}")
        return 1
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())

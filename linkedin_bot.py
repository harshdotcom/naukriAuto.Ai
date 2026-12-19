import argparse
import asyncio
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

from app.linkedin.runner import run_linkedin_bot


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run the LinkedIn bot in mixed mode (Easy Apply + curate company-site jobs)."
    )
    parser.add_argument(
        "--max",
        type=int,
        default=None,
        help="Total jobs to process (Easy Apply + curated company-site). Defaults to LINKEDIN_MAX_APPS (50).",
    )
    parser.add_argument(
        "--easy-only",
        action="store_true",
        help="Restrict search to LinkedIn Easy Apply jobs only (skip curating company-site jobs).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Scrape jobs, portal links & hiring-team profiles without submitting Easy Apply.",
    )
    args = parser.parse_args()

    result = asyncio.run(
        run_linkedin_bot(
            max_applications=args.max,
            dry_run=args.dry_run,
            easy_only=args.easy_only,
        )
    )
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())

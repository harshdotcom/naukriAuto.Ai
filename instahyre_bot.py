"""Run the Instahyre auto-apply bot. Usually launched from the dashboard's Control Center."""

import argparse
import asyncio

from app.core.console import force_utf8_output

force_utf8_output()

from app.core.browser import BrowserUnavailable  # noqa: E402
from app.platforms.instahyre.runner import run_instahyre_bot  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Instahyre automated application bot.")
    parser.add_argument("--max", type=int, default=None, help="Maximum applications this run (default: INSTAHYRE_MAX_APPS).")
    parser.add_argument("--dry-run", action="store_true", help="Scrape recruiter, LinkedIn and JD to the dashboard without clicking Apply.")
    args = parser.parse_args()

    try:
        result = asyncio.run(run_instahyre_bot(max_applications=args.max, dry_run=args.dry_run))
    except BrowserUnavailable as e:
        print(f"❌ Instahyre AutoAI: {e}")
        return 1
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())

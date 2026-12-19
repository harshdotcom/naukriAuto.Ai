import argparse
import asyncio
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

from app.instahyre.runner import run_instahyre_bot


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Instahyre automated application bot.")
    parser.add_argument("--max", type=int, default=None, help="Maximum applications to submit in this run.")
    parser.add_argument("--dry-run", action="store_true", help="Scrape recruiter, LinkedIn, and JD to dashboard without clicking Apply.")
    args = parser.parse_args()

    result = asyncio.run(run_instahyre_bot(max_applications=args.max, dry_run=args.dry_run))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())

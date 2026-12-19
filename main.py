"""Run the Naukri auto-apply bot. Usually launched from the dashboard's Control Center."""

import argparse
import asyncio

from app.core.console import force_utf8_output

force_utf8_output()

# The imports below pull in langchain -> transformers -> torch, which can take
# 30-60s on first launch; print first so the terminal doesn't look frozen.
print("🤖 Naukri AutoAI: Booting up... loading AI engine (first launch can take up to a minute).", flush=True)

from app.platforms.naukri.runner import run_naukri_bot  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Naukri automated application bot.")
    parser.add_argument("--max", type=int, default=None, help="Maximum applications this run (default: NAUKRI_MAX_APPS).")
    args = parser.parse_args()

    result = asyncio.run(run_naukri_bot(max_applications=args.max))
    if not result.get("ok"):
        print(f"❌ Naukri AutoAI: {result.get('error')}")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())

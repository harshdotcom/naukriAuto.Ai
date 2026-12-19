import argparse
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

from app.database.applications_db import import_legacy_reports, init_db
from app.utils.email_digest import send_daily_digest


def main() -> int:
    parser = argparse.ArgumentParser(description="Send the Naukri AutoAI daily application digest email.")
    parser.add_argument("--date", default=None, help="Target date in YYYY-MM-DD (defaults to today).")
    parser.add_argument("--to", default=None, help="Override recipient email (defaults to DIGEST_TO_EMAIL in .env).")
    parser.add_argument("--dry-run", action="store_true", help="Build and log preview without sending email.")
    parser.add_argument("--no-csv", action="store_true", help="Send without attaching the CSV tracker.")
    args = parser.parse_args()

    init_db()
    import_legacy_reports()
    result = send_daily_digest(
        target_date=args.date,
        recipient_override=args.to,
        dry_run=args.dry_run,
        include_csv=not args.no_csv,
    )

    if args.dry_run:
        print(result["digest"]["plain_text"])
        print("\n✅ Dry run complete — no email was sent.")
        return 0

    if result.get("ok"):
        print(f"✅ Daily digest sent to {result['recipient']}: {result['subject']}")
        return 0

    print(f"❌ Failed to send daily digest: {result.get('error')}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

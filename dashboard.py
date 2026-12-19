"""Start the local dashboard — the single place to configure, run and monitor every bot."""

import argparse

from app.core.console import force_utf8_output

force_utf8_output()

from app.core import settings  # noqa: E402
from app.dashboard.server import run_server  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Start the AutoAI local dashboard.")
    parser.add_argument("--host", default=settings.get_str("DASHBOARD_HOST") or "127.0.0.1")
    parser.add_argument("--port", type=int, default=int(settings.get_str("DASHBOARD_PORT") or 8787))
    args = parser.parse_args()
    run_server(host=args.host, port=args.port)


if __name__ == "__main__":
    main()

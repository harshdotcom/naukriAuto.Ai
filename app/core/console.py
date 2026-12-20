"""Console helpers shared by every entrypoint script."""

import sys


def force_utf8_output() -> None:
    """Windows consoles default to cp1252 and crash on the emoji used in logs."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

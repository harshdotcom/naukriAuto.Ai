import argparse
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

from app.mcp.server import run_mcp


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the AutoAI Job Tracker MCP server for Claude (stdio) or ChatGPT (streamable-http)."
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http", "sse"],
        default="stdio",
        help="Transport protocol (default: stdio for Claude Desktop / Claude Code).",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind host for HTTP/SSE transports (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8788,
        help="Bind port for HTTP/SSE transports (default: 8788).",
    )
    args = parser.parse_args()
    run_mcp(transport=args.transport, host=args.host, port=args.port)


if __name__ == "__main__":
    main()

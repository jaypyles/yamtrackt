"""Run Yamtrack MCP: ``python -m app.mcp_server`` (stdio default)."""

from __future__ import annotations

import argparse
import os
import sys


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django

    django.setup()

    from app.mcp_server.server import mcp

    parser = argparse.ArgumentParser(description="Yamtrack MCP server")
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http"),
        default=os.environ.get("YAMTRACK_MCP_TRANSPORT", "stdio"),
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("YAMTRACK_MCP_HOST", "127.0.0.1"),
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("YAMTRACK_MCP_PORT", "23848")),
    )
    parser.add_argument(
        "--path",
        default=os.environ.get("YAMTRACK_MCP_PATH", "/mcp"),
    )
    args = parser.parse_args()

    if args.transport == "stdio":
        mcp.run(transport="stdio")
    else:
        mcp.run(
            transport="streamable-http",
            host=args.host,
            port=args.port,
            streamable_http_path=args.path,
        )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)

# -*- coding: utf-8 -*-
"""Backward-compatible source checkout entrypoint for the packaged MCP server."""

from x_agent_reader.mcp_server import (
    analyze_x_thread,
    detect_platform,
    list_inbox,
    main,
    mcp,
    read_batch,
    read_url,
    read_x_thread,
    run_server,
    x_post,
    x_profile,
    x_search,
    x_trends,
)

__all__ = [
    "analyze_x_thread",
    "detect_platform",
    "list_inbox",
    "main",
    "mcp",
    "read_batch",
    "read_url",
    "read_x_thread",
    "run_server",
    "x_post",
    "x_profile",
    "x_search",
    "x_trends",
]


if __name__ == "__main__":
    raise SystemExit(main())

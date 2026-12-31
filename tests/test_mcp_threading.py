"""Sync MCP tools must never run on the asyncio event loop thread."""

from __future__ import annotations

import asyncio
import threading
import time

from mcp.server.fastmcp import FastMCP

from fonekstra.mcp_tools import _run_sync_tools_in_threads


def test_sync_tools_do_not_block_event_loop() -> None:
    mcp = FastMCP("t")
    seen: dict[str, str] = {}

    @mcp.tool()
    def slow(x: int) -> int:
        seen["thread"] = threading.current_thread().name
        time.sleep(0.5)
        return x * 2

    assert _run_sync_tools_in_threads(mcp) == 1

    async def scenario() -> tuple[float, object]:
        tool = mcp._tool_manager.get_tool("slow")
        task = asyncio.create_task(tool.run({"x": 21}))
        start = time.monotonic()
        await asyncio.sleep(0.05)  # loop must stay responsive while the tool sleeps
        responsive_after = time.monotonic() - start
        return responsive_after, await task

    responsive_after, result = asyncio.run(scenario())
    assert responsive_after < 0.3
    assert result == 42
    assert seen["thread"] != threading.main_thread().name

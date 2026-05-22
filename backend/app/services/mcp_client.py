"""MCP Client for connecting to the arXiv MCP server.

Provides an async context manager that spawns the MCP server as a subprocess
and exposes typed helper methods for calling its tools.
"""

import json
import logging
import sys
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.config import settings

logger = logging.getLogger(__name__)


class MCPArxivClient:
    """Async context manager wrapping an MCP connection to the arXiv server."""

    def __init__(self) -> None:
        self._session: ClientSession | None = None
        self._stdio_cm: Any = None
        self._session_cm: Any = None

    async def __aenter__(self) -> "MCPArxivClient":
        server_params = StdioServerParameters(
            command=settings.MCP_ARXIV_COMMAND,
            args=settings.MCP_ARXIV_ARGS,
        )
        self._stdio_cm = stdio_client(server_params)
        streams = await self._stdio_cm.__aenter__()
        self._session_cm = ClientSession(*streams)
        self._session = await self._session_cm.__aenter__()
        await self._session.initialize()
        logger.info("MCP arXiv client connected")
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        if self._session_cm:
            await self._session_cm.__aexit__(exc_type, exc_val, exc_tb)
        if self._stdio_cm:
            await self._stdio_cm.__aexit__(exc_type, exc_val, exc_tb)
        logger.info("MCP arXiv client disconnected")

    async def list_tools(self) -> list[str]:
        """Return the names of tools available on the MCP server."""
        result = await self._session.list_tools()
        return [t.name for t in result.tools]

    async def search_arxiv(
        self, query: str, max_results: int | None = None
    ) -> list[dict[str, Any]]:
        """Search arXiv via the MCP server tool."""
        args: dict[str, Any] = {"query": query}
        if max_results is not None:
            args["max_results"] = max_results
        logger.info("MCP tool call: search_arxiv | args=%s", args)
        result = await self._session.call_tool("search_arxiv", args)
        text = result.content[0].text
        papers = json.loads(text)
        logger.info("MCP tool response: %d papers returned", len(papers))
        return papers

    async def get_paper_details(self, arxiv_id: str) -> dict[str, Any]:
        """Fetch full metadata for a single arXiv paper via MCP."""
        args = {"arxiv_id": arxiv_id}
        logger.info("MCP tool call: get_paper_details | args=%s", args)
        result = await self._session.call_tool("get_paper_details", args)
        text = result.content[0].text
        paper = json.loads(text)
        logger.info("MCP tool response: paper details retrieved for arXiv ID %s", arxiv_id)
        return paper

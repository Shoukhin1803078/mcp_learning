"""MCP server #2: search. One tool for web search via Tavily."""

import os

from mcp.server.fastmcp import FastMCP
from tavily import TavilyClient

mcp = FastMCP("search")


@mcp.tool()
def web_search(query: str) -> str:
    """Search the web for up-to-date information about a topic."""
    client = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])
    res = client.search(query=query, max_results=3)
    return "\n\n".join(
        f"- {r['title']} ({r['url']})\n  {r['content'][:300]}"
        for r in res.get("results", [])
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")

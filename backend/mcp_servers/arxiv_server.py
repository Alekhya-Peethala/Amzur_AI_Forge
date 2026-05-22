"""MCP Server wrapping the arxiv Python package.

Exposes two tools:
  - search_arxiv: search arXiv for papers matching a query
  - get_paper_details: fetch full metadata for a specific arXiv paper

Run standalone:  python -m mcp_servers.arxiv_server
"""

import json
import logging

import arxiv
from mcp.server.fastmcp import FastMCP

logger = logging.getLogger(__name__)

mcp = FastMCP("arxiv-research")

DEFAULT_MAX_RESULTS = 20


@mcp.tool()
def search_arxiv(query: str, max_results: int = DEFAULT_MAX_RESULTS) -> str:
    """Search arXiv for academic papers matching a query.

    Args:
        query: The search query string (supports arXiv search syntax).
        max_results: Maximum number of results to return (default 20).

    Returns:
        JSON array of paper objects with arxiv_id, title, authors, abstract,
        published date, and pdf_url.
    """
    try:
        client = arxiv.Client(
            page_size=max_results,
            delay_seconds=3.0,
            num_retries=2,
        )
        search = arxiv.Search(
            query=query,
            max_results=max_results,
            sort_by=arxiv.SortCriterion.Relevance,
        )
        papers = []
        for result in client.results(search):
            papers.append({
                "arxiv_id": result.entry_id.split("/abs/")[-1],
                "title": result.title,
                "authors": [a.name for a in result.authors],
                "abstract": result.summary,
                "published": result.published.isoformat() if result.published else None,
                "pdf_url": result.pdf_url,
            })
        return json.dumps(papers)
    except Exception as e:
        logger.warning("arXiv search failed for query %r: %s", query, e)
        return json.dumps([])


@mcp.tool()
def get_paper_details(arxiv_id: str) -> str:
    """Fetch detailed metadata for a specific arXiv paper by its ID.

    Args:
        arxiv_id: The arXiv paper ID (e.g. "2301.00001" or "2301.00001v2").

    Returns:
        JSON object with full paper metadata, or an error message.
    """
    try:
        client = arxiv.Client(
            delay_seconds=3.0,
            num_retries=2,
        )
        search = arxiv.Search(id_list=[arxiv_id])
        results = list(client.results(search))
        if not results:
            return json.dumps({"error": f"Paper {arxiv_id} not found"})

        result = results[0]
        return json.dumps({
            "arxiv_id": result.entry_id.split("/abs/")[-1],
            "title": result.title,
            "authors": [a.name for a in result.authors],
            "abstract": result.summary,
            "published": result.published.isoformat() if result.published else None,
            "updated": result.updated.isoformat() if result.updated else None,
            "pdf_url": result.pdf_url,
            "primary_category": result.primary_category,
            "categories": result.categories,
            "comment": result.comment,
            "journal_ref": result.journal_ref,
            "doi": result.doi,
        })
    except Exception as e:
        logger.warning("arXiv paper lookup failed for %r: %s", arxiv_id, e)
        return json.dumps({"error": str(e)})


if __name__ == "__main__":
    mcp.run()

import logging
from typing import Any

import arxiv

from app.config import settings

logger = logging.getLogger(__name__)


def search_arxiv(query: str, max_results: int | None = None) -> list[dict[str, Any]]:
    """Search arXiv for papers matching *query*.

    Returns a list of dicts with structured metadata.
    Handles API timeouts and empty results gracefully.
    """
    if max_results is None:
        max_results = settings.RESEARCH_MAX_PAPERS_PER_QUERY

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
        papers: list[dict[str, Any]] = []
        for result in client.results(search):
            papers.append({
                "arxiv_id": result.entry_id.split("/abs/")[-1],
                "title": result.title,
                "authors": [a.name for a in result.authors],
                "abstract": result.summary,
                "published": result.published.isoformat() if result.published else None,
                "pdf_url": result.pdf_url,
            })
        return papers
    except Exception as e:
        logger.warning("arXiv search failed for query %r: %s", query, e)
        return []

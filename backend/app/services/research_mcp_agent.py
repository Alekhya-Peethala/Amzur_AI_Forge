"""MCP-based Research Digest Agent — LangGraph orchestration.

Identical workflow to the tool-based research agent (Project 10),
but Node 2 searches arXiv via the MCP arXiv server instead of a
direct Python function call.

Nodes:
  1. generate_queries  — LLM turns topic into arXiv search queries
  2. search_arxiv_mcp  — calls arXiv search via MCP client
  3. rank_papers       — LLM scores & ranks papers by relevance
  4. evaluate_evidence — LLM decides if evidence is sufficient
  5. refine_queries    — LLM generates new queries when evidence is insufficient
  6. generate_digest   — LLM streams a structured research digest

Edges:
  evaluate_evidence → generate_digest  (SUFFICIENT)
  evaluate_evidence → refine_queries   (INSUFFICIENT, loops back to search_arxiv_mcp)
"""

import asyncio
import json
import logging
from functools import partial
from pathlib import Path
from typing import Any, TypedDict

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langgraph.graph import END, StateGraph

from app.ai.llm import llm
from app.config import settings
from app.services.mcp_client import MCPArxivClient

logger = logging.getLogger(__name__)

_prompts_dir = Path(__file__).resolve().parent.parent / "ai" / "prompts"


# ---------------------------------------------------------------------------
# State (identical to Project 10)
# ---------------------------------------------------------------------------

class ResearchMCPState(TypedDict):
    topic: str
    search_queries: list[str]
    papers: list[dict[str, Any]]
    ranked_papers: list[dict[str, Any]]
    evidence_sufficient: bool
    iteration_count: int
    digest: str
    status_updates: list[str]
    user_email: str


# ---------------------------------------------------------------------------
# Helper — parse JSON from LLM output that may include markdown fences
# ---------------------------------------------------------------------------

def _parse_json(text: str) -> Any:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.split("\n")
        lines = [l for l in lines if not l.strip().startswith("```")]
        cleaned = "\n".join(lines).strip()
    return json.loads(cleaned)


async def _invoke_chain(template_file: str, variables: dict, user_email: str) -> str:
    """Build an LCEL chain from a prompt template and invoke it asynchronously."""
    template = (_prompts_dir / template_file).read_text()
    prompt = ChatPromptTemplate.from_template(template)
    chain = prompt | llm | StrOutputParser()
    return await chain.ainvoke(
        variables,
        config={"metadata": {"user_email": user_email}},
    )


# ---------------------------------------------------------------------------
# Node functions — module-level for testability
# ---------------------------------------------------------------------------

async def generate_queries(state: ResearchMCPState) -> dict:
    raw = await _invoke_chain(
        "research_queries.txt",
        {"topic": state["topic"]},
        state["user_email"],
    )
    try:
        queries = _parse_json(raw)
        if not isinstance(queries, list):
            queries = [state["topic"]]
    except (json.JSONDecodeError, ValueError):
        queries = [state["topic"]]

    return {
        "search_queries": state.get("search_queries", []) + queries,
        "status_updates": state["status_updates"] + [
            f"Generated {len(queries)} search queries"
        ],
    }


async def search_arxiv_mcp(state: ResearchMCPState, *, mcp_client: MCPArxivClient) -> dict:
    new_queries = state["search_queries"]
    existing_ids = {p["arxiv_id"] for p in state.get("papers", [])}
    all_papers = list(state.get("papers", []))
    status = list(state["status_updates"])

    for i, query in enumerate(new_queries):
        status.append(
            f"Searching arXiv via MCP (query {i + 1} of {len(new_queries)}): "
            f"{query[:80]}"
        )
        results = await mcp_client.search_arxiv(query)
        for paper in results:
            if paper["arxiv_id"] not in existing_ids:
                all_papers.append(paper)
                existing_ids.add(paper["arxiv_id"])

    status.append(f"Found {len(all_papers)} unique papers total (via MCP)")
    return {
        "papers": all_papers,
        "status_updates": status,
    }


async def rank_papers(state: ResearchMCPState) -> dict:
    papers = state["papers"]
    if not papers:
        return {
            "ranked_papers": [],
            "status_updates": state["status_updates"] + ["No papers to rank"],
        }

    papers_for_ranking = [
        {"arxiv_id": p["arxiv_id"], "title": p["title"], "abstract": p["abstract"][:300]}
        for p in papers
    ]

    raw = await _invoke_chain(
        "research_rank.txt",
        {"topic": state["topic"], "papers_json": json.dumps(papers_for_ranking)},
        state["user_email"],
    )

    try:
        scores = _parse_json(raw)
        score_map = {s["arxiv_id"]: s["relevance_score"] for s in scores}
    except (json.JSONDecodeError, ValueError, KeyError):
        score_map = {p["arxiv_id"]: 5 for p in papers}

    for p in papers:
        p["relevance_score"] = score_map.get(p["arxiv_id"], 5)
    ranked = sorted(papers, key=lambda x: x.get("relevance_score", 0), reverse=True)
    top_n = ranked[:10]

    return {
        "ranked_papers": top_n,
        "status_updates": state["status_updates"] + [
            f"Ranked papers — keeping top {len(top_n)} of {len(papers)}"
        ],
    }


async def evaluate_evidence(state: ResearchMCPState) -> dict:
    iteration = state.get("iteration_count", 1)
    max_iter = settings.RESEARCH_MAX_ITERATIONS
    ranked = state.get("ranked_papers", [])

    if iteration >= max_iter:
        return {
            "evidence_sufficient": True,
            "status_updates": state["status_updates"] + [
                f"Max iterations reached ({max_iter}). Proceeding to digest generation."
            ],
        }

    papers_summary = "\n".join(
        f"- {p['title']}: {p['abstract'][:200]}" for p in ranked
    )

    raw = await _invoke_chain(
        "research_sufficiency.txt",
        {
            "topic": state["topic"],
            "paper_count": len(ranked),
            "iteration": iteration,
            "max_iterations": max_iter,
            "papers_summary": papers_summary,
        },
        state["user_email"],
    )

    sufficient = "INSUFFICIENT" not in raw.upper() and "SUFFICIENT" in raw.upper()
    msg = (
        "Evidence evaluation: sufficient — generating digest..."
        if sufficient
        else "Evidence evaluation: insufficient — refining queries..."
    )
    return {
        "evidence_sufficient": sufficient,
        "status_updates": state["status_updates"] + [msg],
    }


async def refine_queries(state: ResearchMCPState) -> dict:
    covered = ", ".join(p["title"] for p in state.get("ranked_papers", [])[:5])
    existing_qs = json.dumps(state.get("search_queries", []))

    raw = await _invoke_chain(
        "research_refine.txt",
        {
            "topic": state["topic"],
            "existing_queries": existing_qs,
            "covered_areas": covered,
        },
        state["user_email"],
    )

    try:
        new_queries = _parse_json(raw)
        if not isinstance(new_queries, list):
            new_queries = [state["topic"]]
    except (json.JSONDecodeError, ValueError):
        new_queries = [state["topic"] + " recent advances"]

    return {
        "search_queries": new_queries,
        "iteration_count": state.get("iteration_count", 1) + 1,
        "status_updates": state["status_updates"] + [
            f"Refined queries (iteration {state.get('iteration_count', 1) + 1}): {new_queries}"
        ],
    }


async def generate_digest(state: ResearchMCPState) -> dict:
    ranked = state.get("ranked_papers", [])
    papers_detail = ""
    for i, p in enumerate(ranked, 1):
        papers_detail += (
            f"\n--- Paper {i} ---\n"
            f"arXiv ID: {p['arxiv_id']}\n"
            f"Title: {p['title']}\n"
            f"Authors: {', '.join(p.get('authors', []))}\n"
            f"Published: {p.get('published', 'N/A')}\n"
            f"PDF: {p.get('pdf_url', 'N/A')}\n"
            f"Abstract: {p['abstract']}\n"
            f"Relevance Score: {p.get('relevance_score', 'N/A')}\n"
        )

    digest = await _invoke_chain(
        "research_digest.txt",
        {"topic": state["topic"], "papers_detail": papers_detail},
        state["user_email"],
    )

    return {
        "digest": digest,
        "status_updates": state["status_updates"] + ["Digest generation complete"],
    }


def _check_sufficiency(state: ResearchMCPState) -> str:
    if state.get("evidence_sufficient", False):
        return "generate_digest"
    return "refine_queries"


# ---------------------------------------------------------------------------
# Graph construction
# ---------------------------------------------------------------------------

def build_research_mcp_graph(mcp_client: MCPArxivClient) -> StateGraph:
    """Build the research graph with MCP-backed arXiv search."""
    graph = StateGraph(ResearchMCPState)

    graph.add_node("generate_queries", generate_queries)
    graph.add_node("search_arxiv", partial(search_arxiv_mcp, mcp_client=mcp_client))
    graph.add_node("rank_papers", rank_papers)
    graph.add_node("evaluate_evidence", evaluate_evidence)
    graph.add_node("refine_queries", refine_queries)
    graph.add_node("generate_digest", generate_digest)

    graph.set_entry_point("generate_queries")
    graph.add_edge("generate_queries", "search_arxiv")
    graph.add_edge("search_arxiv", "rank_papers")
    graph.add_edge("rank_papers", "evaluate_evidence")
    graph.add_conditional_edges(
        "evaluate_evidence",
        _check_sufficiency,
        {"generate_digest": "generate_digest", "refine_queries": "refine_queries"},
    )
    graph.add_edge("refine_queries", "search_arxiv")
    graph.add_edge("generate_digest", END)

    return graph


# ---------------------------------------------------------------------------
# Streaming runner
# ---------------------------------------------------------------------------

async def run_research_mcp_stream(topic: str, user_email: str):
    """Async generator that yields status updates and digest chunks.

    Spawns the MCP arXiv server, runs the full research workflow, then
    shuts down the server.

    Yields dicts:
        {"type": "status", "message": "..."}
        {"type": "content", "text": "..."}
        {"type": "metadata", ...}  (final event with counts)
    """
    initial_state: ResearchMCPState = {
        "topic": topic,
        "search_queries": [],
        "papers": [],
        "ranked_papers": [],
        "evidence_sufficient": False,
        "iteration_count": 1,
        "digest": "",
        "status_updates": [],
        "user_email": user_email,
    }

    async with MCPArxivClient() as mcp_client:
        compiled_graph = build_research_mcp_graph(mcp_client).compile()

        seen_updates = 0
        search_queries: list[str] = []
        papers_count = 0
        iteration_count = 1

        async for step_output in compiled_graph.astream(initial_state):
            for node_name, state_update in step_output.items():
                logger.info("MCP Research graph completed node: %s", node_name)

                if "search_queries" in state_update:
                    search_queries = state_update["search_queries"]
                if "ranked_papers" in state_update:
                    papers_count = len(state_update["ranked_papers"])
                if "iteration_count" in state_update:
                    iteration_count = state_update["iteration_count"]

                updates = state_update.get("status_updates", [])
                for msg in updates[seen_updates:]:
                    yield {"type": "status", "message": msg}
                seen_updates = len(updates)

                if "digest" in state_update and state_update["digest"]:
                    digest_text = state_update["digest"]
                    chunk_size = 80
                    for i in range(0, len(digest_text), chunk_size):
                        yield {"type": "content", "text": digest_text[i : i + chunk_size]}
                        await asyncio.sleep(0.02)

    yield {
        "type": "metadata",
        "search_queries": search_queries,
        "papers_count": papers_count,
        "iteration_count": iteration_count,
    }


async def run_research_mcp(topic: str, user_email: str) -> dict[str, Any]:
    """Run the full MCP research workflow (non-streaming)."""
    initial_state: ResearchMCPState = {
        "topic": topic,
        "search_queries": [],
        "papers": [],
        "ranked_papers": [],
        "evidence_sufficient": False,
        "iteration_count": 1,
        "digest": "",
        "status_updates": [],
        "user_email": user_email,
    }

    async with MCPArxivClient() as mcp_client:
        compiled_graph = build_research_mcp_graph(mcp_client).compile()
        return await compiled_graph.ainvoke(initial_state)

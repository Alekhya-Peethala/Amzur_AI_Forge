"""Tests for MCP-based Research Digest Agent (Project 12).

Covers: MCP server tools, MCP client, LangGraph agent with MCP,
API endpoints, streaming, auth, and MCP failure handling.
"""

import json
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.research_mcp_agent import (
    ResearchMCPState,
    _check_sufficiency,
    _invoke_chain,
    _parse_json,
    build_research_mcp_graph,
    evaluate_evidence,
    generate_digest,
    generate_queries,
    rank_papers,
    refine_queries,
    search_arxiv_mcp,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _base_state(**overrides) -> ResearchMCPState:
    state: ResearchMCPState = {
        "topic": "quantum computing",
        "search_queries": [],
        "papers": [],
        "ranked_papers": [],
        "evidence_sufficient": False,
        "iteration_count": 1,
        "digest": "",
        "status_updates": [],
        "user_email": "test@amzur.com",
    }
    state.update(overrides)
    return state


SAMPLE_PAPERS = [
    {
        "arxiv_id": "2301.00001",
        "title": "Quantum Computing Advances",
        "authors": ["Alice", "Bob"],
        "abstract": "A paper about quantum computing advances and applications.",
        "published": "2023-01-01T00:00:00",
        "pdf_url": "http://arxiv.org/pdf/2301.00001",
    },
    {
        "arxiv_id": "2301.00002",
        "title": "Quantum Error Correction",
        "authors": ["Charlie"],
        "abstract": "Error correction techniques for quantum circuits.",
        "published": "2023-02-01T00:00:00",
        "pdf_url": "http://arxiv.org/pdf/2301.00002",
    },
]


def _make_arxiv_author(name: str):
    """Create a mock author with proper .name attribute (MagicMock(name=) is special)."""
    return SimpleNamespace(name=name)


# ---------------------------------------------------------------------------
# _parse_json (shared helper)
# ---------------------------------------------------------------------------

class TestParseJson:
    def test_plain_json(self):
        assert _parse_json('["a", "b"]') == ["a", "b"]

    def test_fenced_json(self):
        text = '```json\n["a", "b"]\n```'
        assert _parse_json(text) == ["a", "b"]

    def test_invalid_json_raises(self):
        with pytest.raises(json.JSONDecodeError):
            _parse_json("not json")


# ---------------------------------------------------------------------------
# MCP Server tools (unit tests on the server functions directly)
# ---------------------------------------------------------------------------

class TestMCPServerTools:
    @patch("mcp_servers.arxiv_server.arxiv.Client")
    def test_search_arxiv_tool(self, mock_client_cls):
        from mcp_servers.arxiv_server import search_arxiv

        mock_result = MagicMock()
        mock_result.entry_id = "http://arxiv.org/abs/2301.00001v1"
        mock_result.title = "Test Paper"
        mock_result.authors = [_make_arxiv_author("Author A")]
        mock_result.summary = "An abstract"
        mock_result.published = MagicMock()
        mock_result.published.isoformat.return_value = "2023-01-01T00:00:00"
        mock_result.pdf_url = "http://arxiv.org/pdf/2301.00001v1"

        mock_client = MagicMock()
        mock_client.results.return_value = [mock_result]
        mock_client_cls.return_value = mock_client

        result = search_arxiv("test query", max_results=5)
        papers = json.loads(result)
        assert len(papers) == 1
        assert papers[0]["arxiv_id"] == "2301.00001v1"
        assert papers[0]["title"] == "Test Paper"
        assert papers[0]["authors"] == ["Author A"]

    @patch("mcp_servers.arxiv_server.arxiv.Client")
    def test_search_arxiv_empty(self, mock_client_cls):
        from mcp_servers.arxiv_server import search_arxiv

        mock_client = MagicMock()
        mock_client.results.return_value = []
        mock_client_cls.return_value = mock_client

        result = search_arxiv("nonexistent")
        papers = json.loads(result)
        assert papers == []

    @patch("mcp_servers.arxiv_server.arxiv.Client")
    def test_search_arxiv_error(self, mock_client_cls):
        from mcp_servers.arxiv_server import search_arxiv

        mock_client_cls.side_effect = Exception("API error")
        result = search_arxiv("test")
        papers = json.loads(result)
        assert papers == []

    @patch("mcp_servers.arxiv_server.arxiv.Client")
    def test_get_paper_details(self, mock_client_cls):
        from mcp_servers.arxiv_server import get_paper_details

        mock_result = MagicMock()
        mock_result.entry_id = "http://arxiv.org/abs/2301.00001v1"
        mock_result.title = "Test Paper"
        mock_result.authors = [_make_arxiv_author("Author A")]
        mock_result.summary = "An abstract"
        mock_result.published = MagicMock()
        mock_result.published.isoformat.return_value = "2023-01-01T00:00:00"
        mock_result.updated = MagicMock()
        mock_result.updated.isoformat.return_value = "2023-01-02T00:00:00"
        mock_result.pdf_url = "http://arxiv.org/pdf/2301.00001v1"
        mock_result.primary_category = "quant-ph"
        mock_result.categories = ["quant-ph", "cs.AI"]
        mock_result.comment = "10 pages"
        mock_result.journal_ref = None
        mock_result.doi = None

        mock_client = MagicMock()
        mock_client.results.return_value = [mock_result]
        mock_client_cls.return_value = mock_client

        result = get_paper_details("2301.00001v1")
        data = json.loads(result)
        assert data["arxiv_id"] == "2301.00001v1"
        assert data["primary_category"] == "quant-ph"

    @patch("mcp_servers.arxiv_server.arxiv.Client")
    def test_get_paper_details_not_found(self, mock_client_cls):
        from mcp_servers.arxiv_server import get_paper_details

        mock_client = MagicMock()
        mock_client.results.return_value = []
        mock_client_cls.return_value = mock_client

        result = get_paper_details("9999.99999")
        data = json.loads(result)
        assert "error" in data


# ---------------------------------------------------------------------------
# MCP Client
# ---------------------------------------------------------------------------

class TestMCPClient:
    @pytest.mark.asyncio
    async def test_search_arxiv_via_client(self):
        from app.services.mcp_client import MCPArxivClient

        client = MCPArxivClient()
        mock_session = AsyncMock()

        mock_content = MagicMock()
        mock_content.text = json.dumps(SAMPLE_PAPERS)
        mock_result = MagicMock()
        mock_result.content = [mock_content]
        mock_session.call_tool = AsyncMock(return_value=mock_result)

        client._session = mock_session

        papers = await client.search_arxiv("quantum computing")
        assert len(papers) == 2
        assert papers[0]["arxiv_id"] == "2301.00001"
        mock_session.call_tool.assert_called_once_with(
            "search_arxiv", {"query": "quantum computing"}
        )

    @pytest.mark.asyncio
    async def test_search_arxiv_with_max_results(self):
        from app.services.mcp_client import MCPArxivClient

        client = MCPArxivClient()
        mock_session = AsyncMock()
        mock_content = MagicMock()
        mock_content.text = json.dumps([])
        mock_result = MagicMock()
        mock_result.content = [mock_content]
        mock_session.call_tool = AsyncMock(return_value=mock_result)
        client._session = mock_session

        await client.search_arxiv("test", max_results=5)
        mock_session.call_tool.assert_called_once_with(
            "search_arxiv", {"query": "test", "max_results": 5}
        )

    @pytest.mark.asyncio
    async def test_get_paper_details_via_client(self):
        from app.services.mcp_client import MCPArxivClient

        client = MCPArxivClient()
        mock_session = AsyncMock()
        mock_content = MagicMock()
        mock_content.text = json.dumps({"arxiv_id": "2301.00001", "title": "Test"})
        mock_result = MagicMock()
        mock_result.content = [mock_content]
        mock_session.call_tool = AsyncMock(return_value=mock_result)
        client._session = mock_session

        paper = await client.get_paper_details("2301.00001")
        assert paper["arxiv_id"] == "2301.00001"

    @pytest.mark.asyncio
    async def test_list_tools(self):
        from app.services.mcp_client import MCPArxivClient

        client = MCPArxivClient()
        mock_session = AsyncMock()
        tool1 = SimpleNamespace(name="search_arxiv")
        tool2 = SimpleNamespace(name="get_paper_details")
        mock_tools_result = MagicMock()
        mock_tools_result.tools = [tool1, tool2]
        mock_session.list_tools = AsyncMock(return_value=mock_tools_result)
        client._session = mock_session

        tools = await client.list_tools()
        assert "search_arxiv" in tools
        assert "get_paper_details" in tools


# ---------------------------------------------------------------------------
# LangGraph node functions (module-level, directly testable)
# ---------------------------------------------------------------------------

class TestMCPAgentNodes:
    @pytest.mark.asyncio
    @patch("app.services.research_mcp_agent._invoke_chain", new_callable=AsyncMock)
    async def test_generate_queries(self, mock_chain):
        mock_chain.return_value = '["query1", "query2", "query3"]'
        state = _base_state()
        result = await generate_queries(state)
        assert len(result["search_queries"]) == 3
        assert "Generated 3 search queries" in result["status_updates"][-1]

    @pytest.mark.asyncio
    @patch("app.services.research_mcp_agent._invoke_chain", new_callable=AsyncMock)
    async def test_generate_queries_fallback(self, mock_chain):
        mock_chain.return_value = "not valid json"
        state = _base_state()
        result = await generate_queries(state)
        assert result["search_queries"] == ["quantum computing"]

    @pytest.mark.asyncio
    async def test_search_arxiv_mcp_node(self):
        mock_mcp = AsyncMock()
        mock_mcp.search_arxiv = AsyncMock(return_value=SAMPLE_PAPERS)

        state = _base_state(search_queries=["quantum computing"])
        result = await search_arxiv_mcp(state, mcp_client=mock_mcp)

        assert len(result["papers"]) == 2
        assert "Found 2 unique papers total (via MCP)" in result["status_updates"][-1]
        mock_mcp.search_arxiv.assert_called_once_with("quantum computing")

    @pytest.mark.asyncio
    async def test_search_arxiv_mcp_deduplication(self):
        mock_mcp = AsyncMock()
        mock_mcp.search_arxiv = AsyncMock(return_value=SAMPLE_PAPERS)

        state = _base_state(
            search_queries=["quantum computing"],
            papers=[SAMPLE_PAPERS[0]],
        )
        result = await search_arxiv_mcp(state, mcp_client=mock_mcp)
        assert len(result["papers"]) == 2  # 1 existing + 1 new

    @pytest.mark.asyncio
    async def test_search_arxiv_mcp_server_failure(self):
        mock_mcp = AsyncMock()
        mock_mcp.search_arxiv = AsyncMock(return_value=[])

        state = _base_state(search_queries=["test"])
        result = await search_arxiv_mcp(state, mcp_client=mock_mcp)
        assert result["papers"] == []

    @pytest.mark.asyncio
    @patch("app.services.research_mcp_agent._invoke_chain", new_callable=AsyncMock)
    async def test_rank_papers(self, mock_chain):
        mock_chain.return_value = json.dumps([
            {"arxiv_id": "2301.00001", "relevance_score": 9},
            {"arxiv_id": "2301.00002", "relevance_score": 7},
        ])
        state = _base_state(papers=list(SAMPLE_PAPERS))
        result = await rank_papers(state)
        assert len(result["ranked_papers"]) == 2
        assert result["ranked_papers"][0]["relevance_score"] == 9

    @pytest.mark.asyncio
    @patch("app.services.research_mcp_agent._invoke_chain", new_callable=AsyncMock)
    async def test_rank_papers_empty(self, mock_chain):
        state = _base_state(papers=[])
        result = await rank_papers(state)
        assert result["ranked_papers"] == []

    @pytest.mark.asyncio
    @patch("app.services.research_mcp_agent._invoke_chain", new_callable=AsyncMock)
    async def test_evaluate_evidence_sufficient(self, mock_chain):
        mock_chain.return_value = "SUFFICIENT"
        state = _base_state(ranked_papers=SAMPLE_PAPERS, iteration_count=1)
        result = await evaluate_evidence(state)
        assert result["evidence_sufficient"] is True

    @pytest.mark.asyncio
    @patch("app.services.research_mcp_agent._invoke_chain", new_callable=AsyncMock)
    async def test_evaluate_evidence_insufficient(self, mock_chain):
        mock_chain.return_value = "INSUFFICIENT"
        state = _base_state(ranked_papers=SAMPLE_PAPERS, iteration_count=1)
        result = await evaluate_evidence(state)
        assert result["evidence_sufficient"] is False

    @pytest.mark.asyncio
    async def test_evaluate_evidence_max_iterations(self):
        state = _base_state(ranked_papers=SAMPLE_PAPERS, iteration_count=3)
        result = await evaluate_evidence(state)
        assert result["evidence_sufficient"] is True

    @pytest.mark.asyncio
    @patch("app.services.research_mcp_agent._invoke_chain", new_callable=AsyncMock)
    async def test_refine_queries(self, mock_chain):
        mock_chain.return_value = '["new query 1", "new query 2"]'
        state = _base_state(
            search_queries=["old query"],
            ranked_papers=SAMPLE_PAPERS,
            iteration_count=1,
        )
        result = await refine_queries(state)
        assert len(result["search_queries"]) == 2
        assert result["iteration_count"] == 2

    @pytest.mark.asyncio
    @patch("app.services.research_mcp_agent._invoke_chain", new_callable=AsyncMock)
    async def test_generate_digest(self, mock_chain):
        mock_chain.return_value = "## Research Digest\n\nThis is a test digest."
        state = _base_state(ranked_papers=SAMPLE_PAPERS)
        result = await generate_digest(state)
        assert "Research Digest" in result["digest"]


# ---------------------------------------------------------------------------
# Conditional edge
# ---------------------------------------------------------------------------

class TestCheckSufficiency:
    def test_sufficient_routes_to_digest(self):
        state = _base_state(evidence_sufficient=True)
        assert _check_sufficiency(state) == "generate_digest"

    def test_insufficient_routes_to_refine(self):
        state = _base_state(evidence_sufficient=False)
        assert _check_sufficiency(state) == "refine_queries"


# ---------------------------------------------------------------------------
# Streaming runner
# ---------------------------------------------------------------------------

class TestRunResearchMCPStream:
    @pytest.mark.asyncio
    @patch("app.services.research_mcp_agent._invoke_chain", new_callable=AsyncMock)
    @patch("app.services.research_mcp_agent.MCPArxivClient")
    async def test_stream_yields_events(self, mock_client_cls, mock_chain):
        from app.services.research_mcp_agent import run_research_mcp_stream

        mock_mcp = AsyncMock()
        mock_mcp.search_arxiv = AsyncMock(return_value=SAMPLE_PAPERS)
        mock_client_cls.return_value.__aenter__ = AsyncMock(return_value=mock_mcp)
        mock_client_cls.return_value.__aexit__ = AsyncMock(return_value=None)

        mock_chain.side_effect = [
            '["quantum computing advances"]',
            json.dumps([
                {"arxiv_id": "2301.00001", "relevance_score": 9},
                {"arxiv_id": "2301.00002", "relevance_score": 7},
            ]),
            "SUFFICIENT",
            "## Research Digest\n\nTest digest content.",
        ]

        events = []
        async for event in run_research_mcp_stream("quantum computing", "test@amzur.com"):
            events.append(event)

        types = [e["type"] for e in events]
        assert "status" in types
        assert "content" in types
        assert "metadata" in types

        metadata = [e for e in events if e["type"] == "metadata"][0]
        assert metadata["papers_count"] > 0


# ---------------------------------------------------------------------------
# API endpoint tests
# ---------------------------------------------------------------------------

class TestResearchMCPAPI:
    @pytest.fixture
    def mock_user(self):
        user = MagicMock()
        user.id = uuid.uuid4()
        user.email = "test@amzur.com"
        return user

    @pytest.mark.asyncio
    @patch("app.api.research_mcp.run_research_mcp_stream")
    @patch("app.api.research_mcp.check_rate_limit", new_callable=AsyncMock)
    @patch("app.api.research_mcp.save_digest", new_callable=AsyncMock)
    async def test_stream_endpoint_returns_sse(self, mock_save, mock_rate, mock_stream, mock_user):
        from app.api.research_mcp import research_mcp_stream
        from app.schemas.research_mcp import ResearchMCPRequest

        mock_rate.return_value = True
        mock_save.return_value = MagicMock(id=uuid.uuid4())

        async def fake_stream(topic, email):
            yield {"type": "status", "message": "Working..."}
            yield {"type": "content", "text": "digest text"}
            yield {"type": "metadata", "search_queries": ["q1"], "papers_count": 2, "iteration_count": 1}

        mock_stream.return_value = fake_stream("test", "test@amzur.com")

        request = ResearchMCPRequest(topic="quantum computing")
        db = AsyncMock()

        response = await research_mcp_stream(request, mock_user, db)
        assert response.media_type == "text/event-stream"

    @pytest.mark.asyncio
    @patch("app.api.research_mcp.check_rate_limit", new_callable=AsyncMock)
    async def test_rate_limit_returns_429(self, mock_rate, mock_user):
        from app.api.research_mcp import research_mcp_stream
        from app.schemas.research_mcp import ResearchMCPRequest
        from fastapi import HTTPException

        mock_rate.return_value = False

        request = ResearchMCPRequest(topic="quantum computing")
        db = AsyncMock()

        with pytest.raises(HTTPException) as exc_info:
            await research_mcp_stream(request, mock_user, db)
        assert exc_info.value.status_code == 429

    @pytest.mark.asyncio
    @patch("app.api.research_mcp.run_research_mcp", new_callable=AsyncMock)
    @patch("app.api.research_mcp.check_rate_limit", new_callable=AsyncMock)
    @patch("app.api.research_mcp.save_digest", new_callable=AsyncMock)
    async def test_run_endpoint(self, mock_save, mock_rate, mock_run, mock_user):
        from app.api.research_mcp import research_mcp_run
        from app.schemas.research_mcp import ResearchMCPRequest

        mock_rate.return_value = True
        mock_run.return_value = {
            "search_queries": ["q1"],
            "ranked_papers": SAMPLE_PAPERS,
            "iteration_count": 1,
            "digest": "test digest",
        }
        mock_digest = MagicMock()
        mock_digest.id = uuid.uuid4()
        mock_digest.topic = "quantum computing"
        mock_digest.papers_found_count = 2
        mock_digest.iteration_count = 1
        mock_digest.digest_content = "test digest"
        mock_digest.status = "completed"
        mock_digest.source = "mcp"
        mock_digest.created_at = datetime.now(timezone.utc)
        mock_save.return_value = mock_digest

        request = ResearchMCPRequest(topic="quantum computing")
        db = AsyncMock()

        result = await research_mcp_run(request, mock_user, db)
        assert result.source == "mcp"
        assert result.digest_content == "test digest"

    @pytest.mark.asyncio
    async def test_history_endpoint(self, mock_user):
        from app.api.research_mcp import research_mcp_history

        mock_digest = MagicMock()
        mock_digest.id = uuid.uuid4()
        mock_digest.topic = "quantum computing"
        mock_digest.papers_found_count = 5
        mock_digest.status = "completed"
        mock_digest.source = "mcp"
        mock_digest.created_at = datetime.now(timezone.utc)

        with patch(
            "app.api.research_mcp.get_user_digests",
            new_callable=AsyncMock,
            return_value=[mock_digest],
        ):
            db = AsyncMock()
            result = await research_mcp_history(mock_user, db)
            assert len(result) == 1
            assert result[0].source == "mcp"

    @pytest.mark.asyncio
    async def test_get_digest_endpoint(self, mock_user):
        from app.api.research_mcp import get_research_mcp_digest

        mock_digest = MagicMock()
        mock_digest.id = uuid.uuid4()
        mock_digest.topic = "quantum computing"
        mock_digest.search_queries_used = '["q1", "q2"]'
        mock_digest.papers_found_count = 5
        mock_digest.iteration_count = 2
        mock_digest.digest_content = "digest text"
        mock_digest.status = "completed"
        mock_digest.source = "mcp"
        mock_digest.created_at = datetime.now(timezone.utc)

        with patch(
            "app.api.research_mcp.get_digest_by_id",
            new_callable=AsyncMock,
            return_value=mock_digest,
        ):
            db = AsyncMock()
            result = await get_research_mcp_digest(str(mock_digest.id), mock_user, db)
            assert result.source == "mcp"
            assert result.search_queries_used == ["q1", "q2"]

    @pytest.mark.asyncio
    async def test_get_digest_not_found(self, mock_user):
        from app.api.research_mcp import get_research_mcp_digest
        from fastapi import HTTPException

        with patch(
            "app.api.research_mcp.get_digest_by_id",
            new_callable=AsyncMock,
            return_value=None,
        ):
            db = AsyncMock()
            with pytest.raises(HTTPException) as exc_info:
                await get_research_mcp_digest(str(uuid.uuid4()), mock_user, db)
            assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_get_digest_invalid_id(self, mock_user):
        from app.api.research_mcp import get_research_mcp_digest
        from fastapi import HTTPException

        db = AsyncMock()
        with pytest.raises(HTTPException) as exc_info:
            await get_research_mcp_digest("not-a-uuid", mock_user, db)
        assert exc_info.value.status_code == 400


# ---------------------------------------------------------------------------
# Schema validation
# ---------------------------------------------------------------------------

class TestResearchMCPSchemas:
    def test_request_valid(self):
        from app.schemas.research_mcp import ResearchMCPRequest

        req = ResearchMCPRequest(topic="quantum computing")
        assert req.topic == "quantum computing"
        assert req.thread_id is None

    def test_request_too_short(self):
        from app.schemas.research_mcp import ResearchMCPRequest
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            ResearchMCPRequest(topic="ab")

    def test_response_includes_source(self):
        from app.schemas.research_mcp import ResearchMCPDigestResponse

        resp = ResearchMCPDigestResponse(
            id=str(uuid.uuid4()),
            topic="test",
            search_queries_used=["q1"],
            papers_found_count=5,
            iteration_count=1,
            digest_content="content",
            status="completed",
            source="mcp",
            created_at=datetime.now(timezone.utc),
        )
        assert resp.source == "mcp"

    def test_list_item_includes_source(self):
        from app.schemas.research_mcp import ResearchMCPDigestListItem

        item = ResearchMCPDigestListItem(
            id=str(uuid.uuid4()),
            topic="test",
            papers_found_count=3,
            status="completed",
            source="mcp",
            created_at=datetime.now(timezone.utc),
        )
        assert item.source == "mcp"


# ---------------------------------------------------------------------------
# Model source field
# ---------------------------------------------------------------------------

class TestResearchDigestSourceField:
    def test_model_has_source_field(self):
        from app.models import ResearchDigest

        digest = ResearchDigest(
            topic="test",
            digest_content="content",
            source="mcp",
        )
        assert digest.source == "mcp"

    def test_model_source_field_explicit_tool(self):
        from app.models import ResearchDigest

        digest = ResearchDigest(
            topic="test",
            digest_content="content",
            source="tool",
        )
        assert digest.source == "tool"

    def test_model_column_exists(self):
        """Verify the source column is defined on the model."""
        from app.models import ResearchDigest

        assert hasattr(ResearchDigest, "source")
        table = ResearchDigest.__table__
        assert "source" in table.columns

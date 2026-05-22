"""Tests for Research Digest Agent: arXiv search, LangGraph agent, API endpoints."""

import json
import pytest
from unittest.mock import patch, MagicMock, AsyncMock

from app.services.arxiv_search import search_arxiv
from app.services.research_agent import (
    ResearchState,
    generate_queries,
    search_arxiv_node,
    rank_papers,
    evaluate_evidence,
    refine_queries,
    generate_digest,
    _check_sufficiency,
    _parse_json,
    build_research_graph,
)


# ---------------------------------------------------------------------------
# _parse_json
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
# arXiv search tool
# ---------------------------------------------------------------------------

class TestArxivSearch:
    @patch("app.services.arxiv_search.arxiv.Client")
    def test_search_returns_papers(self, mock_client_cls):
        mock_result = MagicMock()
        mock_result.entry_id = "http://arxiv.org/abs/2301.00001v1"
        mock_result.title = "Test Paper"
        mock_result.authors = [MagicMock(name="Author A")]
        mock_result.summary = "An abstract"
        mock_result.published = MagicMock()
        mock_result.published.isoformat.return_value = "2023-01-01T00:00:00"
        mock_result.pdf_url = "http://arxiv.org/pdf/2301.00001v1"

        mock_client = MagicMock()
        mock_client.results.return_value = [mock_result]
        mock_client_cls.return_value = mock_client

        papers = search_arxiv("test query", max_results=5)
        assert len(papers) == 1
        assert papers[0]["arxiv_id"] == "2301.00001v1"
        assert papers[0]["title"] == "Test Paper"

    @patch("app.services.arxiv_search.arxiv.Client")
    def test_search_handles_empty_results(self, mock_client_cls):
        mock_client = MagicMock()
        mock_client.results.return_value = []
        mock_client_cls.return_value = mock_client

        papers = search_arxiv("nonexistent topic xyz")
        assert papers == []

    @patch("app.services.arxiv_search.arxiv.Client")
    def test_search_handles_api_error(self, mock_client_cls):
        mock_client_cls.side_effect = Exception("API error")
        papers = search_arxiv("test")
        assert papers == []


# ---------------------------------------------------------------------------
# LangGraph node functions
# ---------------------------------------------------------------------------

def _base_state(**overrides) -> ResearchState:
    state: ResearchState = {
        "topic": "machine learning",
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


class TestGenerateQueries:
    @patch("app.services.research_agent._invoke_chain", new_callable=AsyncMock)
    @pytest.mark.asyncio
    async def test_generates_query_list(self, mock_chain):
        mock_chain.return_value = '["query1", "query2"]'
        state = _base_state()
        result = await generate_queries(state)
        assert "search_queries" in result
        assert len(result["search_queries"]) == 2

    @patch("app.services.research_agent._invoke_chain", new_callable=AsyncMock)
    @pytest.mark.asyncio
    async def test_fallback_on_invalid_json(self, mock_chain):
        mock_chain.return_value = "not valid json"
        state = _base_state()
        result = await generate_queries(state)
        assert "search_queries" in result
        assert len(result["search_queries"]) >= 1


class TestSearchArxivNode:
    @patch("app.services.research_agent.search_arxiv")
    @pytest.mark.asyncio
    async def test_deduplicates_results(self, mock_search):
        mock_search.return_value = [
            {"arxiv_id": "001", "title": "P1", "abstract": "A1",
             "authors": [], "published": None, "pdf_url": ""},
        ]
        state = _base_state(search_queries=["q1", "q2"])
        result = await search_arxiv_node(state)
        # Both queries return same paper — should be deduplicated
        assert len(result["papers"]) == 1

    @patch("app.services.research_agent.search_arxiv")
    @pytest.mark.asyncio
    async def test_accumulates_papers(self, mock_search):
        papers_q1 = [{"arxiv_id": "001", "title": "P1", "abstract": "A1",
                       "authors": [], "published": None, "pdf_url": ""}]
        papers_q2 = [{"arxiv_id": "002", "title": "P2", "abstract": "A2",
                       "authors": [], "published": None, "pdf_url": ""}]
        mock_search.side_effect = [papers_q1, papers_q2]

        state = _base_state(search_queries=["q1", "q2"])
        result = await search_arxiv_node(state)
        assert len(result["papers"]) == 2


class TestEvaluateEvidence:
    @patch("app.services.research_agent._invoke_chain", new_callable=AsyncMock)
    @pytest.mark.asyncio
    async def test_sufficient_result(self, mock_chain):
        mock_chain.return_value = "SUFFICIENT"
        state = _base_state(ranked_papers=[{"title": "P", "abstract": "A"}] * 5)
        result = await evaluate_evidence(state)
        assert result["evidence_sufficient"] is True

    @patch("app.services.research_agent._invoke_chain", new_callable=AsyncMock)
    @pytest.mark.asyncio
    async def test_insufficient_result(self, mock_chain):
        mock_chain.return_value = "INSUFFICIENT"
        state = _base_state(ranked_papers=[{"title": "P", "abstract": "A"}])
        result = await evaluate_evidence(state)
        assert mock_chain.called
        assert result["evidence_sufficient"] is False

    @pytest.mark.asyncio
    async def test_max_iterations_forces_sufficient(self):
        state = _base_state(
            iteration_count=3,
            ranked_papers=[{"title": "P", "abstract": "A"}],
        )
        result = await evaluate_evidence(state)
        assert result["evidence_sufficient"] is True


class TestCheckSufficiency:
    def test_sufficient_routes_to_digest(self):
        state = _base_state(evidence_sufficient=True)
        assert _check_sufficiency(state) == "generate_digest"

    def test_insufficient_routes_to_refine(self):
        state = _base_state(evidence_sufficient=False)
        assert _check_sufficiency(state) == "refine_queries"


# ---------------------------------------------------------------------------
# Graph construction
# ---------------------------------------------------------------------------

class TestGraphConstruction:
    def test_build_graph_compiles(self):
        graph = build_research_graph()
        compiled = graph.compile()
        assert compiled is not None


# ---------------------------------------------------------------------------
# API endpoint tests
# ---------------------------------------------------------------------------

class TestResearchAPI:
    @pytest.fixture(autouse=True)
    def setup_client(self):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.services.auth import get_current_user
        from app.models import User

        fake_user = MagicMock(spec=User)
        fake_user.id = "00000000-0000-0000-0000-000000000001"
        fake_user.email = "testuser@amzur.com"

        async def mock_get_current_user():
            return fake_user

        app.dependency_overrides[get_current_user] = mock_get_current_user
        self.client = TestClient(app)
        yield
        app.dependency_overrides.clear()

    def test_research_requires_auth(self):
        from fastapi.testclient import TestClient
        from app.main import app
        app.dependency_overrides.clear()
        unauth_client = TestClient(app)
        resp = unauth_client.post(
            "/api/research/stream",
            json={"topic": "machine learning"},
        )
        assert resp.status_code == 401

    def test_research_rejects_empty_topic(self):
        resp = self.client.post(
            "/api/research/stream",
            json={"topic": "ab"},
        )
        assert resp.status_code == 422

    @patch("app.api.research.check_rate_limit")
    def test_research_rate_limit(self, mock_rate_limit):
        mock_rate_limit.return_value = False
        resp = self.client.post(
            "/api/research/stream",
            json={"topic": "machine learning advances"},
        )
        assert resp.status_code == 429

    @patch("app.api.research.check_rate_limit")
    @patch("app.api.research.run_research")
    @patch("app.api.research.save_digest")
    def test_non_streaming_endpoint(self, mock_save, mock_run, mock_rate_limit):
        mock_rate_limit.return_value = True
        mock_run.return_value = {
            "search_queries": ["q1"],
            "ranked_papers": [{"arxiv_id": "001"}],
            "iteration_count": 1,
            "digest": "# Test Digest",
            "status_updates": [],
        }
        mock_digest = MagicMock()
        mock_digest.id = "00000000-0000-0000-0000-000000000002"
        mock_digest.topic = "ML"
        mock_digest.search_queries_used = '["q1"]'
        mock_digest.papers_found_count = 1
        mock_digest.iteration_count = 1
        mock_digest.digest_content = "# Test Digest"
        mock_digest.status = "completed"
        mock_digest.created_at = "2025-01-01T00:00:00+00:00"
        mock_save.return_value = mock_digest

        resp = self.client.post(
            "/api/research",
            json={"topic": "machine learning advances"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["topic"] == "ML"
        assert data["digest_content"] == "# Test Digest"

    @patch("app.api.research.get_user_digests")
    def test_history_endpoint(self, mock_get_digests):
        mock_get_digests.return_value = []
        resp = self.client.get("/api/research/history")
        assert resp.status_code == 200
        assert resp.json() == []

    @patch("app.api.research.get_digest_by_id")
    def test_get_digest_not_found(self, mock_get):
        mock_get.return_value = None
        resp = self.client.get("/api/research/00000000-0000-0000-0000-000000000099")
        assert resp.status_code == 404

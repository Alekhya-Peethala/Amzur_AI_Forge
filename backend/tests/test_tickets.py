"""Tests for Ticket automation: service layer, rate limiting, and API endpoints."""

import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch, AsyncMock, MagicMock

import httpx


# ---------------------------------------------------------------------------
# Service layer tests
# ---------------------------------------------------------------------------

class TestCheckTicketRateLimit:
    @pytest.mark.asyncio
    async def test_within_limit_returns_true(self):
        """User with fewer than limit tickets in the last hour passes."""
        from app.services.tickets import check_ticket_rate_limit

        mock_result = MagicMock()
        mock_result.scalar_one.return_value = 3
        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        result = await check_ticket_rate_limit(mock_db, "user@amzur.com")
        assert result is True

    @pytest.mark.asyncio
    async def test_at_limit_returns_false(self):
        """User at or exceeding the limit is blocked."""
        from app.services.tickets import check_ticket_rate_limit

        mock_result = MagicMock()
        mock_result.scalar_one.return_value = 10
        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        result = await check_ticket_rate_limit(mock_db, "user@amzur.com")
        assert result is False

    @pytest.mark.asyncio
    async def test_above_limit_returns_false(self):
        """User above the limit is blocked."""
        from app.services.tickets import check_ticket_rate_limit

        mock_result = MagicMock()
        mock_result.scalar_one.return_value = 15
        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        result = await check_ticket_rate_limit(mock_db, "user@amzur.com")
        assert result is False


class TestForwardToN8n:
    @pytest.mark.asyncio
    async def test_successful_forward(self):
        """Successful n8n webhook call returns response data."""
        from app.services.tickets import forward_to_n8n

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "success": True,
            "ticket_id": "TKT-1001",
            "category": "IT Support",
            "priority": "high",
            "assigned_team": "IT Support",
            "status": "open",
            "summary": "Password reset request",
        }
        mock_response.raise_for_status = MagicMock()

        with patch("app.services.tickets.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.post.return_value = mock_response
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            result = await forward_to_n8n("user@amzur.com", "I need a password reset")

        assert result["success"] is True
        assert result["ticket_id"] == "TKT-1001"
        assert result["category"] == "IT Support"
        mock_client.post.assert_called_once()

    @pytest.mark.asyncio
    async def test_forward_includes_correct_payload(self):
        """Verify the payload sent to n8n has the correct structure."""
        from app.services.tickets import forward_to_n8n

        mock_response = MagicMock()
        mock_response.json.return_value = {"success": True, "ticket_id": "TKT-1002"}
        mock_response.raise_for_status = MagicMock()

        with patch("app.services.tickets.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.post.return_value = mock_response
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            await forward_to_n8n("test@amzur.com", "My laptop is broken", "thread-123")

        call_kwargs = mock_client.post.call_args
        payload = call_kwargs.kwargs["json"]
        assert payload["user_email"] == "test@amzur.com"
        assert payload["source"] == "ai_forge_chatbot"
        assert payload["message"] == "My laptop is broken"
        assert payload["thread_id"] == "thread-123"

    @pytest.mark.asyncio
    async def test_forward_includes_api_key_header(self):
        """Verify n8n API key is sent in the header."""
        from app.services.tickets import forward_to_n8n

        mock_response = MagicMock()
        mock_response.json.return_value = {"success": True, "ticket_id": "TKT-1003"}
        mock_response.raise_for_status = MagicMock()

        with patch("app.services.tickets.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.post.return_value = mock_response
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            await forward_to_n8n("test@amzur.com", "Issue description")

        call_kwargs = mock_client.post.call_args
        headers = call_kwargs.kwargs["headers"]
        assert "x-n8n-api-key" in headers

    @pytest.mark.asyncio
    async def test_forward_timeout_raises(self):
        """Timeout from n8n raises TimeoutException."""
        from app.services.tickets import forward_to_n8n

        with patch("app.services.tickets.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.post.side_effect = httpx.TimeoutException("timed out")
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            with pytest.raises(httpx.TimeoutException):
                await forward_to_n8n("test@amzur.com", "Issue description")

    @pytest.mark.asyncio
    async def test_forward_http_error_raises(self):
        """HTTP error from n8n raises HTTPStatusError."""
        from app.services.tickets import forward_to_n8n

        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
            "Server Error", request=MagicMock(), response=mock_response
        )

        with patch("app.services.tickets.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.post.return_value = mock_response
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            with pytest.raises(httpx.HTTPStatusError):
                await forward_to_n8n("test@amzur.com", "Issue description")


class TestGetUserTickets:
    @pytest.mark.asyncio
    async def test_returns_user_tickets(self):
        """Returns list of ticket dicts for a user."""
        from app.services.tickets import get_user_tickets

        mock_row = {
            "id": "uuid-1",
            "ticket_id": "TKT-1001",
            "user_email": "user@amzur.com",
            "issue": "Test issue",
            "category": "IT Support",
            "priority": "medium",
            "status": "open",
            "assigned_team": "IT",
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }
        mock_mappings = MagicMock()
        mock_mappings.all.return_value = [mock_row]
        mock_result = MagicMock()
        mock_result.mappings.return_value = mock_mappings

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        tickets = await get_user_tickets(mock_db, "user@amzur.com")
        assert len(tickets) == 1
        assert tickets[0]["ticket_id"] == "TKT-1001"

    @pytest.mark.asyncio
    async def test_returns_empty_for_no_tickets(self):
        """Returns empty list when user has no tickets."""
        from app.services.tickets import get_user_tickets

        mock_mappings = MagicMock()
        mock_mappings.all.return_value = []
        mock_result = MagicMock()
        mock_result.mappings.return_value = mock_mappings

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        tickets = await get_user_tickets(mock_db, "newuser@amzur.com")
        assert tickets == []


class TestGetTicketById:
    @pytest.mark.asyncio
    async def test_returns_ticket_when_found(self):
        """Returns ticket dict when found for user."""
        from app.services.tickets import get_ticket_by_id

        mock_row = {
            "id": "uuid-1",
            "ticket_id": "TKT-1001",
            "user_email": "user@amzur.com",
            "issue": "Test issue",
            "category": "IT Support",
            "priority": "high",
            "status": "open",
            "assigned_team": "IT",
            "next_action": None,
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }
        mock_mappings = MagicMock()
        mock_mappings.first.return_value = mock_row
        mock_result = MagicMock()
        mock_result.mappings.return_value = mock_mappings

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        ticket = await get_ticket_by_id(mock_db, "TKT-1001", "user@amzur.com")
        assert ticket is not None
        assert ticket["ticket_id"] == "TKT-1001"

    @pytest.mark.asyncio
    async def test_returns_none_when_not_found(self):
        """Returns None when ticket does not exist or belongs to another user."""
        from app.services.tickets import get_ticket_by_id

        mock_mappings = MagicMock()
        mock_mappings.first.return_value = None
        mock_result = MagicMock()
        mock_result.mappings.return_value = mock_mappings

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        ticket = await get_ticket_by_id(mock_db, "TKT-9999", "user@amzur.com")
        assert ticket is None


# ---------------------------------------------------------------------------
# Schema tests
# ---------------------------------------------------------------------------

class TestTicketSchemas:
    def test_create_request_valid(self):
        """Valid ticket creation request."""
        from app.schemas.tickets import TicketCreateRequest
        req = TicketCreateRequest(message="I need help with my laptop, it won't turn on")
        assert req.message == "I need help with my laptop, it won't turn on"
        assert req.thread_id is None

    def test_create_request_with_thread_id(self):
        """Ticket creation request with thread_id."""
        from app.schemas.tickets import TicketCreateRequest
        req = TicketCreateRequest(message="Issue with VPN access", thread_id="thread-abc")
        assert req.thread_id == "thread-abc"

    def test_create_request_too_short(self):
        """Ticket message below minimum length is rejected."""
        from app.schemas.tickets import TicketCreateRequest
        from pydantic import ValidationError
        with pytest.raises(ValidationError):
            TicketCreateRequest(message="short")

    def test_create_response_model(self):
        """Ticket create response model validation."""
        from app.schemas.tickets import TicketCreateResponse
        resp = TicketCreateResponse(
            success=True,
            ticket_id="TKT-1001",
            category="IT Support",
            priority="high",
            assigned_team="IT Support",
            status="open",
            summary="Password reset request",
        )
        assert resp.success is True
        assert resp.ticket_id == "TKT-1001"

    def test_list_item_model(self):
        """Ticket list item model validation."""
        from app.schemas.tickets import TicketListItem
        item = TicketListItem(
            id="uuid-1",
            ticket_id="TKT-1001",
            user_email="user@amzur.com",
            issue="Test issue",
            category="IT Support",
            priority="medium",
            status="open",
            assigned_team="IT",
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        assert item.ticket_id == "TKT-1001"


# ---------------------------------------------------------------------------
# API endpoint tests
# ---------------------------------------------------------------------------

class TestTicketAPIEndpoints:
    @pytest.mark.asyncio
    async def test_create_ticket_success(self):
        """POST /api/tickets/create succeeds with valid input."""
        from app.api.tickets import create_ticket
        from app.schemas.tickets import TicketCreateRequest

        mock_user = MagicMock()
        mock_user.email = "user@amzur.com"
        mock_db = AsyncMock()

        n8n_response = {
            "success": True,
            "ticket_id": "TKT-1001",
            "category": "IT Support",
            "priority": "high",
            "assigned_team": "IT Support",
            "status": "open",
            "summary": "Password reset request",
        }

        with patch("app.api.tickets.check_ticket_rate_limit", new_callable=AsyncMock, return_value=True):
            with patch("app.api.tickets.forward_to_n8n", new_callable=AsyncMock, return_value=n8n_response):
                request = TicketCreateRequest(message="I need a password reset for my account")
                result = await create_ticket(request, mock_user, mock_db)

        assert result.success is True
        assert result.ticket_id == "TKT-1001"
        assert result.category == "IT Support"

    @pytest.mark.asyncio
    async def test_create_ticket_rate_limited(self):
        """POST /api/tickets/create returns 429 when rate limited."""
        from app.api.tickets import create_ticket
        from app.schemas.tickets import TicketCreateRequest
        from fastapi import HTTPException

        mock_user = MagicMock()
        mock_user.email = "spammer@amzur.com"
        mock_db = AsyncMock()

        with patch("app.api.tickets.check_ticket_rate_limit", new_callable=AsyncMock, return_value=False):
            request = TicketCreateRequest(message="Yet another ticket request please")
            with pytest.raises(HTTPException) as exc_info:
                await create_ticket(request, mock_user, mock_db)
            assert exc_info.value.status_code == 429

    @pytest.mark.asyncio
    async def test_create_ticket_n8n_timeout(self):
        """POST /api/tickets/create returns 504 on n8n timeout."""
        from app.api.tickets import create_ticket
        from app.schemas.tickets import TicketCreateRequest
        from fastapi import HTTPException

        mock_user = MagicMock()
        mock_user.email = "user@amzur.com"
        mock_db = AsyncMock()

        with patch("app.api.tickets.check_ticket_rate_limit", new_callable=AsyncMock, return_value=True):
            with patch("app.api.tickets.forward_to_n8n", new_callable=AsyncMock, side_effect=httpx.TimeoutException("timed out")):
                request = TicketCreateRequest(message="I need help with my laptop battery")
                with pytest.raises(HTTPException) as exc_info:
                    await create_ticket(request, mock_user, mock_db)
                assert exc_info.value.status_code == 504

    @pytest.mark.asyncio
    async def test_create_ticket_n8n_error(self):
        """POST /api/tickets/create returns 502 on n8n HTTP error."""
        from app.api.tickets import create_ticket
        from app.schemas.tickets import TicketCreateRequest
        from fastapi import HTTPException

        mock_user = MagicMock()
        mock_user.email = "user@amzur.com"
        mock_db = AsyncMock()

        mock_resp = MagicMock()
        mock_resp.status_code = 500

        with patch("app.api.tickets.check_ticket_rate_limit", new_callable=AsyncMock, return_value=True):
            with patch(
                "app.api.tickets.forward_to_n8n",
                new_callable=AsyncMock,
                side_effect=httpx.HTTPStatusError("err", request=MagicMock(), response=mock_resp),
            ):
                request = TicketCreateRequest(message="I need help with my VPN connection")
                with pytest.raises(HTTPException) as exc_info:
                    await create_ticket(request, mock_user, mock_db)
                assert exc_info.value.status_code == 502

    @pytest.mark.asyncio
    async def test_list_tickets_success(self):
        """GET /api/tickets returns list of user tickets."""
        from app.api.tickets import list_tickets

        mock_user = MagicMock()
        mock_user.email = "user@amzur.com"
        mock_db = AsyncMock()

        tickets_data = [
            {
                "id": "uuid-1",
                "ticket_id": "TKT-1001",
                "user_email": "user@amzur.com",
                "issue": "Test issue",
                "category": "IT Support",
                "priority": "medium",
                "status": "open",
                "assigned_team": "IT",
                "created_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            }
        ]

        with patch("app.api.tickets.get_user_tickets", new_callable=AsyncMock, return_value=tickets_data):
            result = await list_tickets(mock_user, mock_db)

        assert len(result) == 1
        assert result[0].ticket_id == "TKT-1001"

    @pytest.mark.asyncio
    async def test_get_ticket_success(self):
        """GET /api/tickets/{ticket_id} returns the ticket."""
        from app.api.tickets import get_ticket

        mock_user = MagicMock()
        mock_user.email = "user@amzur.com"
        mock_db = AsyncMock()

        ticket_data = {
            "id": "uuid-1",
            "ticket_id": "TKT-1001",
            "user_email": "user@amzur.com",
            "issue": "Test issue",
            "category": "IT Support",
            "priority": "high",
            "status": "open",
            "assigned_team": "IT",
            "next_action": None,
            "created_at": datetime.now(timezone.utc),
            "updated_at": datetime.now(timezone.utc),
        }

        with patch("app.api.tickets.get_ticket_by_id", new_callable=AsyncMock, return_value=ticket_data):
            result = await get_ticket("TKT-1001", mock_user, mock_db)

        assert result.ticket_id == "TKT-1001"
        assert result.priority == "high"

    @pytest.mark.asyncio
    async def test_get_ticket_not_found(self):
        """GET /api/tickets/{ticket_id} returns 404 when not found."""
        from app.api.tickets import get_ticket
        from fastapi import HTTPException

        mock_user = MagicMock()
        mock_user.email = "user@amzur.com"
        mock_db = AsyncMock()

        with patch("app.api.tickets.get_ticket_by_id", new_callable=AsyncMock, return_value=None):
            with pytest.raises(HTTPException) as exc_info:
                await get_ticket("TKT-9999", mock_user, mock_db)
            assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_create_ticket_invalid_n8n_response(self):
        """POST /api/tickets/create returns 502 when n8n response is invalid."""
        from app.api.tickets import create_ticket
        from app.schemas.tickets import TicketCreateRequest
        from fastapi import HTTPException

        mock_user = MagicMock()
        mock_user.email = "user@amzur.com"
        mock_db = AsyncMock()

        # n8n returns success=false
        bad_response = {"success": False, "error": "Something went wrong"}

        with patch("app.api.tickets.check_ticket_rate_limit", new_callable=AsyncMock, return_value=True):
            with patch("app.api.tickets.forward_to_n8n", new_callable=AsyncMock, return_value=bad_response):
                request = TicketCreateRequest(message="I need help with my account settings")
                with pytest.raises(HTTPException) as exc_info:
                    await create_ticket(request, mock_user, mock_db)
                assert exc_info.value.status_code == 502


# ---------------------------------------------------------------------------
# Status update tests
# ---------------------------------------------------------------------------

class TestTicketStatusUpdateSchemas:
    def test_status_update_request_valid(self):
        """Valid status update request."""
        from app.schemas.tickets import TicketStatusUpdateRequest
        req = TicketStatusUpdateRequest(status="closed")
        assert req.status == "closed"

    def test_status_update_request_empty_rejected(self):
        """Empty status is rejected."""
        from app.schemas.tickets import TicketStatusUpdateRequest
        from pydantic import ValidationError
        with pytest.raises(ValidationError):
            TicketStatusUpdateRequest(status="")

    def test_status_update_response_model(self):
        """Status update response model validation."""
        from app.schemas.tickets import TicketStatusUpdateResponse
        resp = TicketStatusUpdateResponse(
            success=True,
            ticket_id="TKT-1001",
            status="closed",
            message="Ticket status updated successfully",
        )
        assert resp.success is True
        assert resp.status == "closed"

    def test_valid_ticket_statuses_constant(self):
        """VALID_TICKET_STATUSES contains expected values."""
        from app.schemas.tickets import VALID_TICKET_STATUSES
        assert "open" in VALID_TICKET_STATUSES
        assert "in_progress" in VALID_TICKET_STATUSES
        assert "resolved" in VALID_TICKET_STATUSES
        assert "closed" in VALID_TICKET_STATUSES


class TestForwardStatusUpdateToN8n:
    @pytest.mark.asyncio
    async def test_successful_status_update(self):
        """Successful n8n status webhook call returns response."""
        from app.services.tickets import forward_status_update_to_n8n

        mock_response = MagicMock()
        mock_response.json.return_value = {
            "success": True,
            "ticket_id": "TKT-1001",
            "status": "closed",
            "message": "Ticket status updated successfully",
        }
        mock_response.raise_for_status = MagicMock()

        with patch("app.services.tickets.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.post.return_value = mock_response
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            result = await forward_status_update_to_n8n(
                "user@amzur.com", "TKT-1001", "closed", "thread-abc"
            )

        assert result["success"] is True
        assert result["ticket_id"] == "TKT-1001"

    @pytest.mark.asyncio
    async def test_status_update_payload_structure(self):
        """Verify the payload sent to n8n status webhook."""
        from app.services.tickets import forward_status_update_to_n8n

        mock_response = MagicMock()
        mock_response.json.return_value = {"success": True}
        mock_response.raise_for_status = MagicMock()

        with patch("app.services.tickets.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.post.return_value = mock_response
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            await forward_status_update_to_n8n(
                "test@amzur.com", "TKT-2001", "resolved", "thread-xyz"
            )

        call_kwargs = mock_client.post.call_args
        payload = call_kwargs.kwargs["json"]
        assert payload["user_email"] == "test@amzur.com"
        assert payload["source"] == "ai_forge_chatbot"
        assert payload["status"] == "resolved"
        assert payload["thread_id"] == "thread-xyz"
        assert payload["ticket_id"] == "TKT-2001"

    @pytest.mark.asyncio
    async def test_status_update_timeout_raises(self):
        """Timeout from n8n status webhook raises TimeoutException."""
        from app.services.tickets import forward_status_update_to_n8n

        with patch("app.services.tickets.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.post.side_effect = httpx.TimeoutException("timed out")
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            with pytest.raises(httpx.TimeoutException):
                await forward_status_update_to_n8n(
                    "test@amzur.com", "TKT-1001", "closed"
                )


class TestGetTicketUnscoped:
    @pytest.mark.asyncio
    async def test_returns_ticket_when_found(self):
        """Returns ticket dict regardless of user."""
        from app.services.tickets import get_ticket_unscoped

        mock_row = {
            "id": "uuid-1",
            "ticket_id": "TKT-1001",
            "user_email": "user@amzur.com",
            "status": "open",
            "thread_id": "thread-abc",
        }
        mock_mappings = MagicMock()
        mock_mappings.first.return_value = mock_row
        mock_result = MagicMock()
        mock_result.mappings.return_value = mock_mappings

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        ticket = await get_ticket_unscoped(mock_db, "TKT-1001")
        assert ticket is not None
        assert ticket["ticket_id"] == "TKT-1001"

    @pytest.mark.asyncio
    async def test_returns_none_when_not_found(self):
        """Returns None when ticket doesn't exist."""
        from app.services.tickets import get_ticket_unscoped

        mock_mappings = MagicMock()
        mock_mappings.first.return_value = None
        mock_result = MagicMock()
        mock_result.mappings.return_value = mock_mappings

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        ticket = await get_ticket_unscoped(mock_db, "TKT-9999")
        assert ticket is None


class TestUpdateTicketStatusEndpoint:
    @pytest.mark.asyncio
    async def test_status_update_success(self):
        """PATCH /api/tickets/{id}/status succeeds for owner with valid status."""
        from app.api.tickets import update_ticket_status
        from app.schemas.tickets import TicketStatusUpdateRequest

        mock_user = MagicMock()
        mock_user.email = "user@amzur.com"
        mock_db = AsyncMock()

        ticket_data = {
            "id": "uuid-1",
            "ticket_id": "TKT-1001",
            "user_email": "user@amzur.com",
            "status": "open",
            "thread_id": "thread-abc",
        }
        n8n_response = {
            "success": True,
            "ticket_id": "TKT-1001",
            "status": "closed",
            "message": "Ticket status updated successfully",
        }

        with patch("app.api.tickets.get_ticket_unscoped", new_callable=AsyncMock, return_value=ticket_data):
            with patch("app.api.tickets.forward_status_update_to_n8n", new_callable=AsyncMock, return_value=n8n_response):
                request = TicketStatusUpdateRequest(status="closed")
                result = await update_ticket_status("TKT-1001", request, mock_user, mock_db)

        assert result.success is True
        assert result.ticket_id == "TKT-1001"
        assert result.status == "closed"

    @pytest.mark.asyncio
    async def test_status_update_ticket_not_found(self):
        """PATCH returns 404 when ticket doesn't exist."""
        from app.api.tickets import update_ticket_status
        from app.schemas.tickets import TicketStatusUpdateRequest
        from fastapi import HTTPException

        mock_user = MagicMock()
        mock_user.email = "user@amzur.com"
        mock_db = AsyncMock()

        with patch("app.api.tickets.get_ticket_unscoped", new_callable=AsyncMock, return_value=None):
            request = TicketStatusUpdateRequest(status="closed")
            with pytest.raises(HTTPException) as exc_info:
                await update_ticket_status("TKT-9999", request, mock_user, mock_db)
            assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_status_update_forbidden_not_owner(self):
        """PATCH returns 403 when user doesn't own the ticket."""
        from app.api.tickets import update_ticket_status
        from app.schemas.tickets import TicketStatusUpdateRequest
        from fastapi import HTTPException

        mock_user = MagicMock()
        mock_user.email = "other@amzur.com"
        mock_db = AsyncMock()

        ticket_data = {
            "id": "uuid-1",
            "ticket_id": "TKT-1001",
            "user_email": "owner@amzur.com",
            "status": "open",
            "thread_id": None,
        }

        with patch("app.api.tickets.get_ticket_unscoped", new_callable=AsyncMock, return_value=ticket_data):
            request = TicketStatusUpdateRequest(status="closed")
            with pytest.raises(HTTPException) as exc_info:
                await update_ticket_status("TKT-1001", request, mock_user, mock_db)
            assert exc_info.value.status_code == 403

    @pytest.mark.asyncio
    async def test_status_update_invalid_status(self):
        """PATCH returns 400 for invalid status value."""
        from app.api.tickets import update_ticket_status
        from app.schemas.tickets import TicketStatusUpdateRequest
        from fastapi import HTTPException

        mock_user = MagicMock()
        mock_user.email = "user@amzur.com"
        mock_db = AsyncMock()

        request = TicketStatusUpdateRequest(status="invalid_status")
        with pytest.raises(HTTPException) as exc_info:
            await update_ticket_status("TKT-1001", request, mock_user, mock_db)
        assert exc_info.value.status_code == 400

    @pytest.mark.asyncio
    async def test_status_update_no_change(self):
        """PATCH returns 400 when status is already the requested value."""
        from app.api.tickets import update_ticket_status
        from app.schemas.tickets import TicketStatusUpdateRequest
        from fastapi import HTTPException

        mock_user = MagicMock()
        mock_user.email = "user@amzur.com"
        mock_db = AsyncMock()

        ticket_data = {
            "id": "uuid-1",
            "ticket_id": "TKT-1001",
            "user_email": "user@amzur.com",
            "status": "closed",
            "thread_id": None,
        }

        with patch("app.api.tickets.get_ticket_unscoped", new_callable=AsyncMock, return_value=ticket_data):
            request = TicketStatusUpdateRequest(status="closed")
            with pytest.raises(HTTPException) as exc_info:
                await update_ticket_status("TKT-1001", request, mock_user, mock_db)
            assert exc_info.value.status_code == 400

    @pytest.mark.asyncio
    async def test_status_update_n8n_timeout(self):
        """PATCH returns 504 on n8n timeout."""
        from app.api.tickets import update_ticket_status
        from app.schemas.tickets import TicketStatusUpdateRequest
        from fastapi import HTTPException

        mock_user = MagicMock()
        mock_user.email = "user@amzur.com"
        mock_db = AsyncMock()

        ticket_data = {
            "id": "uuid-1",
            "ticket_id": "TKT-1001",
            "user_email": "user@amzur.com",
            "status": "open",
            "thread_id": None,
        }

        with patch("app.api.tickets.get_ticket_unscoped", new_callable=AsyncMock, return_value=ticket_data):
            with patch("app.api.tickets.forward_status_update_to_n8n", new_callable=AsyncMock, side_effect=httpx.TimeoutException("timeout")):
                request = TicketStatusUpdateRequest(status="closed")
                with pytest.raises(HTTPException) as exc_info:
                    await update_ticket_status("TKT-1001", request, mock_user, mock_db)
                assert exc_info.value.status_code == 504

    @pytest.mark.asyncio
    async def test_status_update_n8n_http_error(self):
        """PATCH returns 502 on n8n HTTP error."""
        from app.api.tickets import update_ticket_status
        from app.schemas.tickets import TicketStatusUpdateRequest
        from fastapi import HTTPException

        mock_user = MagicMock()
        mock_user.email = "user@amzur.com"
        mock_db = AsyncMock()

        ticket_data = {
            "id": "uuid-1",
            "ticket_id": "TKT-1001",
            "user_email": "user@amzur.com",
            "status": "open",
            "thread_id": None,
        }

        mock_resp = MagicMock()
        mock_resp.status_code = 500

        with patch("app.api.tickets.get_ticket_unscoped", new_callable=AsyncMock, return_value=ticket_data):
            with patch(
                "app.api.tickets.forward_status_update_to_n8n",
                new_callable=AsyncMock,
                side_effect=httpx.HTTPStatusError("err", request=MagicMock(), response=mock_resp),
            ):
                request = TicketStatusUpdateRequest(status="closed")
                with pytest.raises(HTTPException) as exc_info:
                    await update_ticket_status("TKT-1001", request, mock_user, mock_db)
                assert exc_info.value.status_code == 502

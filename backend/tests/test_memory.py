"""Tests for conversation memory (last 5 exchanges) in the chat service."""

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.chat import (
    MAX_MEMORY_EXCHANGES,
    MAX_MEMORY_MESSAGES,
    _build_history,
    fetch_thread_memory,
)


# ---------------------------------------------------------------------------
# _build_history unit tests
# ---------------------------------------------------------------------------

class TestBuildHistory:
    def test_builds_correct_langchain_types(self):
        raw = [
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "Hi there"},
        ]
        result = _build_history(raw)
        assert len(result) == 2
        assert result[0].__class__.__name__ == "HumanMessage"
        assert result[0].content == "Hello"
        assert result[1].__class__.__name__ == "AIMessage"
        assert result[1].content == "Hi there"

    def test_skips_unknown_roles(self):
        raw = [
            {"role": "system", "content": "ignored"},
            {"role": "user", "content": "valid"},
        ]
        result = _build_history(raw)
        assert len(result) == 1
        assert result[0].content == "valid"

    def test_skips_empty_content(self):
        raw = [
            {"role": "user", "content": ""},
            {"role": "assistant", "content": "reply"},
        ]
        result = _build_history(raw)
        assert len(result) == 1
        assert result[0].content == "reply"

    def test_skips_missing_role(self):
        raw = [{"content": "no role"}]
        result = _build_history(raw)
        assert len(result) == 0

    def test_empty_input(self):
        assert _build_history([]) == []


# ---------------------------------------------------------------------------
# fetch_thread_memory unit tests
# ---------------------------------------------------------------------------

def _make_message(role: str, content: str, minutes_ago: int):
    """Create a mock Message ORM object."""
    msg = MagicMock()
    msg.role = role
    msg.content = content
    msg.created_at = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    return msg


class TestFetchThreadMemory:
    @pytest.mark.asyncio
    async def test_returns_last_n_messages_in_order(self):
        """When more messages exist than the window, only the latest are returned."""
        user_id = uuid.uuid4()
        thread_id = uuid.uuid4()

        # Simulate 14 messages (7 exchanges) – only the last 10 should be kept.
        all_msgs = []
        for i in range(7):
            all_msgs.append(_make_message("user", f"q{i}", 14 - 2 * i))
            all_msgs.append(_make_message("assistant", f"a{i}", 13 - 2 * i))

        # DB returns newest-first, limited to MAX_MEMORY_MESSAGES
        db_result_rows = list(reversed(all_msgs))[:MAX_MEMORY_MESSAGES]

        scalars_mock = MagicMock()
        scalars_mock.all.return_value = db_result_rows

        result_mock = MagicMock()
        result_mock.scalars.return_value = scalars_mock

        db = AsyncMock()
        db.execute.return_value = result_mock

        memory = await fetch_thread_memory(db, user_id, thread_id)

        assert len(memory) == MAX_MEMORY_MESSAGES
        # First entry should be the oldest in the window
        assert memory[0]["content"] == "q2"
        assert memory[0]["role"] == "user"
        # Last entry should be the newest
        assert memory[-1]["content"] == "a6"
        assert memory[-1]["role"] == "assistant"

    @pytest.mark.asyncio
    async def test_fewer_than_window_returns_all(self):
        """When thread has fewer messages than the window, return all of them."""
        user_id = uuid.uuid4()
        thread_id = uuid.uuid4()

        msgs = [
            _make_message("user", "hello", 2),
            _make_message("assistant", "hi", 1),
        ]
        db_result_rows = list(reversed(msgs))

        scalars_mock = MagicMock()
        scalars_mock.all.return_value = db_result_rows

        result_mock = MagicMock()
        result_mock.scalars.return_value = scalars_mock

        db = AsyncMock()
        db.execute.return_value = result_mock

        memory = await fetch_thread_memory(db, user_id, thread_id)

        assert len(memory) == 2
        assert memory[0]["role"] == "user"
        assert memory[1]["role"] == "assistant"

    @pytest.mark.asyncio
    async def test_empty_thread_returns_empty(self):
        """New thread with no messages returns an empty list."""
        scalars_mock = MagicMock()
        scalars_mock.all.return_value = []

        result_mock = MagicMock()
        result_mock.scalars.return_value = scalars_mock

        db = AsyncMock()
        db.execute.return_value = result_mock

        memory = await fetch_thread_memory(db, uuid.uuid4(), uuid.uuid4())
        assert memory == []

    @pytest.mark.asyncio
    async def test_filters_invalid_roles(self):
        """Messages with unexpected roles are excluded from memory."""
        msgs = [
            _make_message("system", "sys prompt", 3),
            _make_message("user", "question", 2),
            _make_message("assistant", "answer", 1),
        ]
        db_result_rows = list(reversed(msgs))

        scalars_mock = MagicMock()
        scalars_mock.all.return_value = db_result_rows

        result_mock = MagicMock()
        result_mock.scalars.return_value = scalars_mock

        db = AsyncMock()
        db.execute.return_value = result_mock

        memory = await fetch_thread_memory(db, uuid.uuid4(), uuid.uuid4())
        roles = [m["role"] for m in memory]
        assert "system" not in roles
        assert len(memory) == 2


# ---------------------------------------------------------------------------
# Integration-style: 7+ exchanges, window = 5
# ---------------------------------------------------------------------------

class TestMemoryWindowIntegration:
    @pytest.mark.asyncio
    async def test_seven_exchanges_returns_five(self):
        """Simulates 7 full exchanges; memory must contain exactly the last 5."""
        user_id = uuid.uuid4()
        thread_id = uuid.uuid4()

        all_msgs = []
        for i in range(7):
            all_msgs.append(_make_message("user", f"user-msg-{i}", 14 - 2 * i))
            all_msgs.append(_make_message("assistant", f"bot-msg-{i}", 13 - 2 * i))

        # DB query returns newest-first, limited
        db_result_rows = list(reversed(all_msgs))[:MAX_MEMORY_MESSAGES]

        scalars_mock = MagicMock()
        scalars_mock.all.return_value = db_result_rows

        result_mock = MagicMock()
        result_mock.scalars.return_value = scalars_mock

        db = AsyncMock()
        db.execute.return_value = result_mock

        memory = await fetch_thread_memory(db, user_id, thread_id)

        assert len(memory) == MAX_MEMORY_MESSAGES  # 10 messages = 5 exchanges
        # Should NOT contain the first 2 exchanges (indices 0 and 1)
        contents = [m["content"] for m in memory]
        assert "user-msg-0" not in contents
        assert "bot-msg-0" not in contents
        assert "user-msg-1" not in contents
        assert "bot-msg-1" not in contents
        # Should contain exchange 2 through 6
        assert "user-msg-2" in contents
        assert "bot-msg-6" in contents

    @pytest.mark.asyncio
    async def test_user_isolation_via_query_params(self):
        """Verify the DB query filters by both user_id and thread_id."""
        user_id = uuid.uuid4()
        thread_id = uuid.uuid4()

        scalars_mock = MagicMock()
        scalars_mock.all.return_value = []

        result_mock = MagicMock()
        result_mock.scalars.return_value = scalars_mock

        db = AsyncMock()
        db.execute.return_value = result_mock

        await fetch_thread_memory(db, user_id, thread_id)

        # Verify execute was called (the query uses user_id and thread_id filters)
        db.execute.assert_called_once()
        call_args = db.execute.call_args
        # The first positional arg is the select statement
        query = call_args[0][0]
        compiled = str(query.compile(compile_kwargs={"literal_binds": False}))
        assert "thread_id" in compiled
        assert "user_id" in compiled


# ---------------------------------------------------------------------------
# Constants sanity
# ---------------------------------------------------------------------------

class TestConstants:
    def test_max_memory_exchanges(self):
        assert MAX_MEMORY_EXCHANGES == 5

    def test_max_memory_messages(self):
        assert MAX_MEMORY_MESSAGES == 10

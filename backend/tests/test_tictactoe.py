"""Tests for Tic Tac Toe: game logic, agent move, win detection, API endpoints."""

import json
import pytest
from unittest.mock import patch, MagicMock, AsyncMock

from app.services.tictactoe import (
    _empty_board,
    _get_available_moves,
    _check_winner,
    _is_draw,
    _board_display,
    _get_winning_line,
    _minimax_move,
    get_agent_move,
    _game_status_after_move,
)


# ---------------------------------------------------------------------------
# Board helpers
# ---------------------------------------------------------------------------

class TestBoardHelpers:
    def test_empty_board(self):
        board = _empty_board()
        assert len(board) == 3
        assert all(len(row) == 3 for row in board)
        assert all(cell == "" for row in board for cell in row)

    def test_available_moves_empty_board(self):
        board = _empty_board()
        moves = _get_available_moves(board)
        assert len(moves) == 9

    def test_available_moves_partial(self):
        board = [["X", "", ""], ["", "O", ""], ["", "", ""]]
        moves = _get_available_moves(board)
        assert len(moves) == 7
        assert (0, 0) not in moves
        assert (1, 1) not in moves

    def test_available_moves_full_board(self):
        board = [["X", "O", "X"], ["O", "X", "O"], ["O", "X", "O"]]
        moves = _get_available_moves(board)
        assert len(moves) == 0

    def test_board_display(self):
        board = [["X", "", "O"], ["", "X", ""], ["O", "", "X"]]
        display = _board_display(board)
        assert "X" in display
        assert "O" in display
        assert "." in display


# ---------------------------------------------------------------------------
# Win detection
# ---------------------------------------------------------------------------

class TestWinDetection:
    def test_row_win(self):
        for r in range(3):
            board = _empty_board()
            board[r] = ["X", "X", "X"]
            assert _check_winner(board) == "X"

    def test_col_win(self):
        for c in range(3):
            board = _empty_board()
            for r in range(3):
                board[r][c] = "O"
            assert _check_winner(board) == "O"

    def test_main_diagonal_win(self):
        board = _empty_board()
        board[0][0] = board[1][1] = board[2][2] = "X"
        assert _check_winner(board) == "X"

    def test_anti_diagonal_win(self):
        board = _empty_board()
        board[0][2] = board[1][1] = board[2][0] = "O"
        assert _check_winner(board) == "O"

    def test_no_winner(self):
        board = [["X", "O", ""], ["", "X", ""], ["", "", ""]]
        assert _check_winner(board) is None

    def test_draw(self):
        board = [["X", "O", "X"], ["X", "O", "O"], ["O", "X", "X"]]
        assert _check_winner(board) is None
        assert _is_draw(board) is True

    def test_not_draw_with_moves_left(self):
        board = [["X", "O", ""], ["", "", ""], ["", "", ""]]
        assert _is_draw(board) is False

    def test_winning_line_row(self):
        board = _empty_board()
        board[1] = ["O", "O", "O"]
        line = _get_winning_line(board)
        assert line == [[1, 0], [1, 1], [1, 2]]

    def test_winning_line_diagonal(self):
        board = _empty_board()
        board[0][0] = board[1][1] = board[2][2] = "X"
        line = _get_winning_line(board)
        assert line == [[0, 0], [1, 1], [2, 2]]

    def test_no_winning_line(self):
        board = _empty_board()
        assert _get_winning_line(board) is None


# ---------------------------------------------------------------------------
# Game status after move
# ---------------------------------------------------------------------------

class TestGameStatus:
    def test_user_wins(self):
        board = [["X", "X", "X"], ["O", "O", ""], ["", "", ""]]
        status, winner = _game_status_after_move(board, "X")
        assert status == "user_wins"
        assert winner == "X"

    def test_agent_wins(self):
        board = [["O", "O", "O"], ["X", "X", ""], ["", "", ""]]
        status, winner = _game_status_after_move(board, "O")
        assert status == "agent_wins"
        assert winner == "O"

    def test_draw_status(self):
        board = [["X", "O", "X"], ["X", "O", "O"], ["O", "X", "X"]]
        status, winner = _game_status_after_move(board, "X")
        assert status == "draw"
        assert winner is None

    def test_in_progress(self):
        board = [["X", "", ""], ["", "O", ""], ["", "", ""]]
        status, winner = _game_status_after_move(board, "X")
        assert status == "in_progress"
        assert winner is None


# ---------------------------------------------------------------------------
# Minimax
# ---------------------------------------------------------------------------

class TestMinimax:
    def test_wins_when_possible(self):
        # O can win at (0,2)
        board = [["O", "O", ""], ["X", "X", ""], ["", "", ""]]
        move = _minimax_move(board)
        assert move == (0, 2)

    def test_blocks_opponent(self):
        # X is about to win at (0,2) — O should block
        board = [["X", "X", ""], ["O", "", ""], ["", "", ""]]
        move = _minimax_move(board)
        assert move == (0, 2)

    def test_picks_center_on_empty(self):
        board = [["X", "", ""], ["", "", ""], ["", "", ""]]
        move = _minimax_move(board)
        # Minimax should pick center (1,1) as best
        assert move == (1, 1)


# ---------------------------------------------------------------------------
# Agent move (LLM + fallback)
# ---------------------------------------------------------------------------

class TestAgentMove:
    @pytest.mark.asyncio
    async def test_llm_move_used(self):
        board = [["X", "", ""], ["", "", ""], ["", "", ""]]
        with patch("app.services.tictactoe._llm_move", new_callable=AsyncMock) as mock:
            mock.return_value = (1, 1)
            move, strategy = await get_agent_move(board, "test@amzur.com")
            assert move == (1, 1)
            assert strategy == "llm"

    @pytest.mark.asyncio
    async def test_minimax_fallback(self):
        board = [["X", "", ""], ["", "", ""], ["", "", ""]]
        with patch("app.services.tictactoe._llm_move", new_callable=AsyncMock) as mock:
            mock.return_value = None  # LLM fails
            move, strategy = await get_agent_move(board, "test@amzur.com")
            assert strategy == "minimax"
            assert board[move[0]][move[1]] == ""  # valid cell

    @pytest.mark.asyncio
    async def test_no_available_moves_raises(self):
        board = [["X", "O", "X"], ["O", "X", "O"], ["O", "X", "O"]]
        with pytest.raises(ValueError, match="No available moves"):
            await get_agent_move(board, "test@amzur.com")


# ---------------------------------------------------------------------------
# API endpoint tests
# ---------------------------------------------------------------------------

class TestTicTacToeAPI:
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

    def test_new_game_requires_auth(self):
        from fastapi.testclient import TestClient
        from app.main import app
        app.dependency_overrides.clear()
        unauth_client = TestClient(app)
        resp = unauth_client.post("/api/tictactoe/new")
        assert resp.status_code == 401

    @patch("app.api.tictactoe.create_game")
    def test_new_game(self, mock_create):
        mock_game = MagicMock()
        mock_game.id = "00000000-0000-0000-0000-000000000010"
        mock_game.board = '[["","",""],["","",""],["","",""]]'
        mock_game.status = "in_progress"
        mock_game.winner = None
        mock_game.moves_history = "[]"
        mock_game.created_at = MagicMock(isoformat=MagicMock(return_value="2025-01-01T00:00:00+00:00"))
        mock_game.updated_at = MagicMock(isoformat=MagicMock(return_value="2025-01-01T00:00:00+00:00"))
        mock_create.return_value = mock_game

        resp = self.client.post("/api/tictactoe/new")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "in_progress"
        assert len(data["board"]) == 3

    @patch("app.api.tictactoe.apply_user_move")
    @patch("app.api.tictactoe.get_game")
    def test_valid_move(self, mock_get, mock_apply):
        mock_game = MagicMock()
        mock_game.status = "in_progress"
        mock_game.board = '[["","",""],["","",""],["","",""]]'
        mock_get.return_value = mock_game

        mock_apply.return_value = {
            "board": [["X", "", ""], ["", "O", ""], ["", "", ""]],
            "status": "in_progress",
            "winner": None,
            "winning_line": None,
            "agent_move": {"row": 1, "col": 1},
            "strategy": "llm",
            "moves_history": [
                {"player": "X", "row": 0, "col": 0},
                {"player": "O", "row": 1, "col": 1},
            ],
        }

        resp = self.client.post(
            "/api/tictactoe/move",
            json={"game_id": "00000000-0000-0000-0000-000000000010", "row": 0, "col": 0},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["board"][0][0] == "X"
        assert data["agent_move"]["row"] == 1

    @patch("app.api.tictactoe.get_game")
    def test_move_on_occupied_cell(self, mock_get):
        mock_game = MagicMock()
        mock_game.status = "in_progress"
        mock_game.board = '[["X","",""],["","",""],["","",""]]'
        mock_get.return_value = mock_game

        resp = self.client.post(
            "/api/tictactoe/move",
            json={"game_id": "00000000-0000-0000-0000-000000000010", "row": 0, "col": 0},
        )
        assert resp.status_code == 400
        assert "occupied" in resp.json()["detail"]["error"]

    @patch("app.api.tictactoe.get_game")
    def test_move_on_finished_game(self, mock_get):
        mock_game = MagicMock()
        mock_game.status = "user_wins"
        mock_get.return_value = mock_game

        resp = self.client.post(
            "/api/tictactoe/move",
            json={"game_id": "00000000-0000-0000-0000-000000000010", "row": 0, "col": 0},
        )
        assert resp.status_code == 400
        assert "game_over" in resp.json()["detail"]["error"]

    def test_move_out_of_bounds(self):
        resp = self.client.post(
            "/api/tictactoe/move",
            json={"game_id": "00000000-0000-0000-0000-000000000010", "row": 3, "col": 0},
        )
        assert resp.status_code == 422  # pydantic validation

    @patch("app.api.tictactoe.get_game")
    def test_game_not_found(self, mock_get):
        mock_get.return_value = None
        resp = self.client.post(
            "/api/tictactoe/move",
            json={"game_id": "00000000-0000-0000-0000-000000000099", "row": 0, "col": 0},
        )
        assert resp.status_code == 404

    @patch("app.api.tictactoe.get_user_games")
    def test_history_endpoint(self, mock_get):
        mock_get.return_value = []
        resp = self.client.get("/api/tictactoe/history")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_invalid_game_id(self):
        resp = self.client.post(
            "/api/tictactoe/move",
            json={"game_id": "not-a-uuid", "row": 0, "col": 0},
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# End-to-end scenario (unit-level)
# ---------------------------------------------------------------------------

class TestEndToEnd:
    def test_play_to_user_win(self):
        """Simulate a game where user wins on top row."""
        board = _empty_board()

        # User: X at (0,0)
        board[0][0] = "X"
        assert _check_winner(board) is None

        # Agent: O at (1,1)
        board[1][1] = "O"
        assert _check_winner(board) is None

        # User: X at (0,1)
        board[0][1] = "X"
        assert _check_winner(board) is None

        # Agent: O at (2,0)
        board[2][0] = "O"
        assert _check_winner(board) is None

        # User: X at (0,2) — wins!
        board[0][2] = "X"
        assert _check_winner(board) == "X"
        assert _get_winning_line(board) == [[0, 0], [0, 1], [0, 2]]

    def test_play_to_draw(self):
        """Full board, no winner."""
        board = [["X", "O", "X"], ["X", "O", "O"], ["O", "X", "X"]]
        assert _check_winner(board) is None
        assert _is_draw(board) is True
        assert _get_winning_line(board) is None

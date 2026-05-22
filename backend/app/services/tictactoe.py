"""Tic Tac Toe game service — game logic, win detection, AI agent move."""
import json
import logging
import random
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm import llm
from app.config import settings
from app.models import TicTacToeGame

logger = logging.getLogger(__name__)

_prompts_dir = Path(__file__).resolve().parent.parent / "ai" / "prompts"

EMPTY = ""
X = "X"
O = "O"


# ---------------------------------------------------------------------------
# Board helpers
# ---------------------------------------------------------------------------

def _empty_board() -> list[list[str]]:
    return [["", "", ""], ["", "", ""], ["", "", ""]]


def _get_available_moves(board: list[list[str]]) -> list[tuple[int, int]]:
    return [(r, c) for r in range(3) for c in range(3) if board[r][c] == ""]


def _check_winner(board: list[list[str]]) -> Optional[str]:
    """Return 'X', 'O', or None."""
    lines = []
    for i in range(3):
        lines.append(board[i])                          # rows
        lines.append([board[r][i] for r in range(3)])   # cols
    lines.append([board[i][i] for i in range(3)])       # main diag
    lines.append([board[i][2 - i] for i in range(3)])   # anti diag

    for line in lines:
        if line[0] != "" and line[0] == line[1] == line[2]:
            return line[0]
    return None


def _is_draw(board: list[list[str]]) -> bool:
    return _check_winner(board) is None and len(_get_available_moves(board)) == 0


def _board_display(board: list[list[str]]) -> str:
    rows = []
    for r in range(3):
        cells = [board[r][c] if board[r][c] else "." for c in range(3)]
        rows.append(f"  {cells[0]} | {cells[1]} | {cells[2]}")
    return "\n  ---------\n".join(rows)


def _get_winning_line(board: list[list[str]]) -> Optional[list[list[int]]]:
    """Return the 3 cells of the winning line, or None."""
    lines = [
        [(i, 0), (i, 1), (i, 2)] for i in range(3)            # rows
    ] + [
        [(0, j), (1, j), (2, j)] for j in range(3)            # cols
    ] + [
        [(0, 0), (1, 1), (2, 2)],                              # main diag
        [(0, 2), (1, 1), (2, 0)],                              # anti diag
    ]
    for line in lines:
        vals = [board[r][c] for r, c in line]
        if vals[0] != "" and vals[0] == vals[1] == vals[2]:
            return [[r, c] for r, c in line]
    return None


# ---------------------------------------------------------------------------
# Minimax fallback
# ---------------------------------------------------------------------------

def _minimax(board: list[list[str]], is_maximizing: bool) -> int:
    winner = _check_winner(board)
    if winner == O:
        return 1
    if winner == X:
        return -1
    if _is_draw(board):
        return 0

    if is_maximizing:
        best = -2
        for r, c in _get_available_moves(board):
            board[r][c] = O
            best = max(best, _minimax(board, False))
            board[r][c] = ""
        return best
    else:
        best = 2
        for r, c in _get_available_moves(board):
            board[r][c] = X
            best = min(best, _minimax(board, True))
            board[r][c] = ""
        return best


def _minimax_move(board: list[list[str]]) -> tuple[int, int]:
    best_score = -2
    best_move = None
    for r, c in _get_available_moves(board):
        board[r][c] = O
        score = _minimax(board, False)
        board[r][c] = ""
        if score > best_score:
            best_score = score
            best_move = (r, c)
    return best_move  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# LLM agent move
# ---------------------------------------------------------------------------

async def _llm_move(board: list[list[str]], user_email: str) -> Optional[tuple[int, int]]:
    """Ask the LLM for a move. Returns (row, col) or None on failure."""
    available = _get_available_moves(board)
    if not available:
        return None

    template = (_prompts_dir / "tictactoe_move.txt").read_text()
    prompt = ChatPromptTemplate.from_template(template)
    chain = prompt | llm | StrOutputParser()

    for attempt in range(2):
        try:
            raw = await chain.ainvoke(
                {
                    "board_display": _board_display(board),
                    "available_moves": ", ".join(f"{r},{c}" for r, c in available),
                },
                config={"metadata": {"user_email": user_email}},
            )
            logger.info("LLM TicTacToe response (attempt %d): %s", attempt + 1, raw.strip())

            match = re.search(r"(\d)\s*,\s*(\d)", raw.strip())
            if match:
                row, col = int(match.group(1)), int(match.group(2))
                if (row, col) in available:
                    logger.info("LLM move accepted: %d,%d", row, col)
                    return (row, col)
                logger.warning("LLM returned occupied/invalid cell: %d,%d", row, col)
            else:
                logger.warning("LLM response unparseable: %s", raw.strip())
        except Exception as e:
            logger.warning("LLM move failed (attempt %d): %s", attempt + 1, e)

    return None


async def get_agent_move(board: list[list[str]], user_email: str) -> tuple[tuple[int, int], str]:
    """Get the agent's move using LLM with minimax fallback.

    Returns ((row, col), strategy_used).
    """
    available = _get_available_moves(board)
    if not available:
        raise ValueError("No available moves")

    # Try LLM first
    move = await _llm_move(board, user_email)
    if move is not None:
        return move, "llm"

    # Fallback: minimax
    logger.info("Falling back to minimax for agent move")
    move = _minimax_move(board)
    if move is not None:
        return move, "minimax"

    # Last resort: random
    logger.info("Falling back to random for agent move")
    return random.choice(available), "random"


# ---------------------------------------------------------------------------
# Game state helpers
# ---------------------------------------------------------------------------

def _game_status_after_move(board: list[list[str]], player: str) -> tuple[str, Optional[str]]:
    """Return (status, winner) after a move."""
    winner = _check_winner(board)
    if winner:
        status = "user_wins" if winner == X else "agent_wins"
        return status, winner
    if _is_draw(board):
        return "draw", None
    return "in_progress", None


# ---------------------------------------------------------------------------
# DB operations
# ---------------------------------------------------------------------------

async def create_game(db: AsyncSession, user_id: uuid.UUID) -> TicTacToeGame:
    game = TicTacToeGame(
        user_id=user_id,
        board=json.dumps(_empty_board()),
        status="in_progress",
        moves_history=json.dumps([]),
    )
    db.add(game)
    await db.commit()
    await db.refresh(game)
    return game


async def get_game(db: AsyncSession, game_id: uuid.UUID, user_id: uuid.UUID) -> Optional[TicTacToeGame]:
    result = await db.execute(
        select(TicTacToeGame).where(
            TicTacToeGame.id == game_id,
            TicTacToeGame.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


async def get_user_games(db: AsyncSession, user_id: uuid.UUID) -> list[TicTacToeGame]:
    result = await db.execute(
        select(TicTacToeGame)
        .where(TicTacToeGame.user_id == user_id)
        .order_by(TicTacToeGame.created_at.desc())
        .limit(50)
    )
    return list(result.scalars().all())


async def apply_user_move(
    db: AsyncSession,
    game: TicTacToeGame,
    row: int,
    col: int,
    user_email: str,
) -> dict:
    """Apply user move, then compute and apply agent move.

    Returns dict with board, status, winner, winning_line, agent_move, strategy.
    """
    board = json.loads(game.board)
    moves = json.loads(game.moves_history)

    # Apply user move
    board[row][col] = X
    moves.append({"player": "X", "row": row, "col": col})

    status, winner = _game_status_after_move(board, X)

    agent_move = None
    strategy = None

    if status == "in_progress":
        # Agent's turn
        (ar, ac), strategy = await get_agent_move(board, user_email)
        board[ar][ac] = O
        moves.append({"player": "O", "row": ar, "col": ac})
        agent_move = {"row": ar, "col": ac}
        status, winner = _game_status_after_move(board, O)

    # Update DB
    game.board = json.dumps(board)
    game.moves_history = json.dumps(moves)
    game.status = status
    game.winner = winner
    game.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(game)

    return {
        "board": board,
        "status": status,
        "winner": winner,
        "winning_line": _get_winning_line(board),
        "agent_move": agent_move,
        "strategy": strategy,
        "moves_history": moves,
    }

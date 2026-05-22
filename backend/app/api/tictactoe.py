"""Tic Tac Toe API endpoints."""
import json
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import User
from app.schemas.tictactoe import (
    GameHistoryItem,
    GameStateResponse,
    MoveRequest,
    MoveResponse,
)
from app.services.auth import get_current_user
from app.services.tictactoe import apply_user_move, create_game, get_game, get_user_games

router = APIRouter()


@router.post("/tictactoe/new", response_model=GameStateResponse)
async def new_game(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    game = await create_game(db, current_user.id)
    return GameStateResponse(
        game_id=str(game.id),
        board=json.loads(game.board),
        status=game.status,
        winner=game.winner,
        winning_line=None,
        moves_history=json.loads(game.moves_history),
        created_at=game.created_at.isoformat(),
        updated_at=game.updated_at.isoformat(),
    )


@router.post("/tictactoe/move", response_model=MoveResponse)
async def make_move(
    request: MoveRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        game_id = uuid.UUID(request.game_id)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail={"error": "invalid_id", "message": "Invalid game ID"},
        )

    game = await get_game(db, game_id, current_user.id)
    if not game:
        raise HTTPException(
            status_code=404,
            detail={"error": "not_found", "message": "Game not found"},
        )

    if game.status != "in_progress":
        raise HTTPException(
            status_code=400,
            detail={"error": "game_over", "message": f"Game is already over: {game.status}"},
        )

    board = json.loads(game.board)
    if board[request.row][request.col] != "":
        raise HTTPException(
            status_code=400,
            detail={"error": "cell_occupied", "message": "That cell is already occupied"},
        )

    result = await apply_user_move(db, game, request.row, request.col, current_user.email)
    return MoveResponse(**result)


@router.get("/tictactoe/state/{game_id}", response_model=GameStateResponse)
async def game_state(
    game_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        gid = uuid.UUID(game_id)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail={"error": "invalid_id", "message": "Invalid game ID"},
        )

    game = await get_game(db, gid, current_user.id)
    if not game:
        raise HTTPException(
            status_code=404,
            detail={"error": "not_found", "message": "Game not found"},
        )

    board = json.loads(game.board)
    from app.services.tictactoe import _get_winning_line
    return GameStateResponse(
        game_id=str(game.id),
        board=board,
        status=game.status,
        winner=game.winner,
        winning_line=_get_winning_line(board),
        moves_history=json.loads(game.moves_history),
        created_at=game.created_at.isoformat(),
        updated_at=game.updated_at.isoformat(),
    )


@router.get("/tictactoe/history", response_model=list[GameHistoryItem])
async def game_history(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    games = await get_user_games(db, current_user.id)
    return [
        GameHistoryItem(
            game_id=str(g.id),
            status=g.status,
            winner=g.winner,
            created_at=g.created_at.isoformat(),
        )
        for g in games
    ]

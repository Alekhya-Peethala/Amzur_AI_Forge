"""Pydantic schemas for Tic Tac Toe endpoints."""
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class MoveRequest(BaseModel):
    game_id: str
    row: int = Field(ge=0, le=2)
    col: int = Field(ge=0, le=2)


class AgentMove(BaseModel):
    row: int
    col: int


class GameStateResponse(BaseModel):
    game_id: str
    board: list[list[str]]
    status: str
    winner: Optional[str] = None
    winning_line: Optional[list[list[int]]] = None
    moves_history: list[dict]
    created_at: str
    updated_at: str


class MoveResponse(BaseModel):
    board: list[list[str]]
    status: str
    winner: Optional[str] = None
    winning_line: Optional[list[list[int]]] = None
    agent_move: Optional[AgentMove] = None
    strategy: Optional[str] = None
    moves_history: list[dict]


class GameHistoryItem(BaseModel):
    game_id: str
    status: str
    winner: Optional[str] = None
    created_at: str

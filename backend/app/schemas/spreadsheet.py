"""Schemas for spreadsheet query feature."""

from typing import Optional

from pydantic import BaseModel


class SheetLoadRequest(BaseModel):
    url: str


class SheetLoadResponse(BaseModel):
    source: str
    file_name: str
    rows: int
    columns: int
    column_names: list[str]
    preview: list[dict]


class SpreadsheetQueryRequest(BaseModel):
    question: str
    session_id: str


class SpreadsheetQueryResponse(BaseModel):
    question: str
    answer: str
    code: Optional[str] = None

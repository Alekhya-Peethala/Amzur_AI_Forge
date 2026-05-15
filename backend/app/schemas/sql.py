"""Schemas for database SQL Q&A feature."""

from typing import Optional

from pydantic import BaseModel


class SchemaListResponse(BaseModel):
    schemas: list[str]


class TableInfo(BaseModel):
    table_name: str
    columns: list[dict]


class SchemaDetailResponse(BaseModel):
    database: str
    tables: list[TableInfo]
    foreign_keys: list[dict]


class SQLQueryRequest(BaseModel):
    question: str
    database: str
    thread_id: Optional[str] = None


class SQLQueryResponse(BaseModel):
    thread_id: str
    database: str
    question: str
    generated_sql: str
    answer: str
    columns: list[str]
    rows: list[dict]
    row_count: int
    truncated: bool

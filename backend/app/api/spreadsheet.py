"""API endpoints for spreadsheet (CSV/Excel/Google Sheets) natural-language querying."""

import asyncio
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, UploadFile

from app.models import User
from app.schemas.spreadsheet import (
    SheetLoadRequest,
    SheetLoadResponse,
    SpreadsheetQueryRequest,
    SpreadsheetQueryResponse,
)
from app.services.auth import get_current_user
from app.services.sheets_service import (
    load_csv_as_dataframe,
    load_excel_as_dataframe,
    load_sheet_as_dataframe,
)
from app.services.spreadsheet_agent import run_spreadsheet_query

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/spreadsheet", tags=["spreadsheet"])

# In-memory session store: session_id → DataFrame
# Simple approach for stateless per-user sessions
_df_sessions: dict[str, "pd.DataFrame"] = {}


def _store_df(df: "pd.DataFrame") -> str:
    """Store a DataFrame in memory and return a session ID."""
    session_id = uuid.uuid4().hex[:12]
    _df_sessions[session_id] = df
    # Limit total sessions to prevent unbounded memory growth
    if len(_df_sessions) > 100:
        oldest = list(_df_sessions.keys())[0]
        del _df_sessions[oldest]
    return session_id


def _get_df(session_id: str) -> "pd.DataFrame":
    """Retrieve a DataFrame by session ID."""
    import pandas as pd
    df = _df_sessions.get(session_id)
    if df is None:
        raise HTTPException(
            status_code=404,
            detail={"error": "session_not_found", "message": "Data session expired or not found. Please reload the file."},
        )
    return df


def _df_preview(df: "pd.DataFrame", rows: int = 5) -> list[dict]:
    """Return first N rows as list of dicts with string values for JSON safety."""
    preview = df.head(rows).fillna("")
    result = []
    for _, row in preview.iterrows():
        result.append({str(k): str(v) for k, v in row.items()})
    return result


@router.post("/upload", response_model=SheetLoadResponse)
async def upload_spreadsheet(
    file: UploadFile,
    current_user: User = Depends(get_current_user),
):
    """Upload a CSV or Excel file and load it for querying."""
    content_type = file.content_type or ""
    file_name = file.filename or "uploaded_file"
    lower_name = file_name.lower()

    raw_bytes = await file.read()

    if not raw_bytes:
        raise HTTPException(
            status_code=400,
            detail={"error": "empty_file", "message": "Uploaded file is empty."},
        )

    max_bytes = 20 * 1024 * 1024
    if len(raw_bytes) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail={"error": "file_too_large", "message": "File exceeds 20MB limit."},
        )

    try:
        if lower_name.endswith(".csv") or "csv" in content_type:
            df = load_csv_as_dataframe(raw_bytes, file_name)
        elif lower_name.endswith((".xlsx", ".xls")) or "spreadsheet" in content_type or "excel" in content_type:
            df = load_excel_as_dataframe(raw_bytes, file_name)
        else:
            raise HTTPException(
                status_code=415,
                detail={"error": "unsupported_type", "message": "Only .csv and .xlsx files are supported."},
            )
    except ValueError as e:
        raise HTTPException(status_code=422, detail={"error": "parse_error", "message": str(e)})

    session_id = _store_df(df)

    return SheetLoadResponse(
        source=session_id,
        file_name=file_name,
        rows=len(df),
        columns=len(df.columns),
        column_names=list(df.columns),
        preview=_df_preview(df),
    )


@router.post("/load-sheet", response_model=SheetLoadResponse)
async def load_google_sheet(
    request: SheetLoadRequest,
    current_user: User = Depends(get_current_user),
):
    """Load a Google Sheet by URL for querying."""
    logger.info("Loading Google Sheet: url=%s, user=%s", request.url[:80], current_user.email)

    try:
        df = await asyncio.to_thread(load_sheet_as_dataframe, request.url)
    except ValueError as e:
        logger.warning("Sheet load validation error: %s", e)
        raise HTTPException(status_code=422, detail={"error": "sheet_error", "message": str(e)})
    except PermissionError as e:
        logger.warning("Sheet permission denied: %s", e)
        raise HTTPException(status_code=403, detail={"error": "permission_error", "message": str(e)})
    except RuntimeError as e:
        logger.error("Sheet load runtime error: %s", e)
        raise HTTPException(status_code=500, detail={"error": "sheets_api_error", "message": str(e)})
    except Exception as e:
        logger.exception("Unexpected error loading Google Sheet")
        raise HTTPException(
            status_code=500,
            detail={"error": "unexpected_error", "message": f"Unexpected error: {type(e).__name__}: {e}"},
        )

    session_id = _store_df(df)

    return SheetLoadResponse(
        source=session_id,
        file_name=f"Google Sheet",
        rows=len(df),
        columns=len(df.columns),
        column_names=list(df.columns),
        preview=_df_preview(df),
    )


@router.post("/query", response_model=SpreadsheetQueryResponse)
async def query_spreadsheet(
    request: SpreadsheetQueryRequest,
    current_user: User = Depends(get_current_user),
):
    """Ask a natural-language question about loaded spreadsheet data."""
    df = _get_df(request.session_id)

    if not request.question.strip():
        raise HTTPException(
            status_code=400,
            detail={"error": "invalid_request", "message": "Question cannot be empty."},
        )

    try:
        result = run_spreadsheet_query(df, request.question)
    except ValueError as e:
        raise HTTPException(status_code=422, detail={"error": "query_error", "message": str(e)})
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail={"error": "agent_error", "message": str(e)})

    return SpreadsheetQueryResponse(
        question=request.question,
        answer=result["answer"],
        code=result.get("code"),
    )

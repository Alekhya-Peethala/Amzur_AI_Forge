"""API endpoints for natural-language-to-SQL database querying."""

import json
import logging
import re
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.chains.sql import sql_answer_chain, sql_generate_chain
from app.database import get_db
from app.models import User
from app.schemas.sql import (
    SchemaDetailResponse,
    SchemaListResponse,
    SQLQueryRequest,
    SQLQueryResponse,
    TableInfo,
)
from app.services.auth import get_current_user
from app.services.chat import _build_history, ensure_thread, fetch_thread_memory, save_message
from app.services.sql_database import (
    build_schema_context,
    execute_query,
    get_foreign_keys,
    get_schema_tables,
    list_schemas,
    test_connection,
    validate_sql,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/sql", tags=["sql"])


@router.get("/schemas", response_model=SchemaListResponse)
async def get_schemas(current_user: User = Depends(get_current_user)):
    """List available MySQL databases/schemas."""
    try:
        schemas = list_schemas()
        return SchemaListResponse(schemas=schemas)
    except Exception as e:
        logger.error("Failed to list schemas: %s", e)
        raise HTTPException(
            status_code=503,
            detail={"error": "database_error", "message": f"Cannot connect to MySQL: {e}"},
        )


@router.get("/schemas/{database}", response_model=SchemaDetailResponse)
async def get_schema_detail(
    database: str,
    current_user: User = Depends(get_current_user),
):
    """Get tables, columns, and relationships for a database."""
    try:
        tables_raw = get_schema_tables(database)
        tables = [TableInfo(**t) for t in tables_raw]
        fks = get_foreign_keys(database)
        return SchemaDetailResponse(database=database, tables=tables, foreign_keys=fks)
    except Exception as e:
        logger.error("Schema introspection failed for %s: %s", database, e)
        raise HTTPException(
            status_code=400,
            detail={"error": "schema_error", "message": str(e)},
        )


@router.get("/test")
async def test_mysql_connection(current_user: User = Depends(get_current_user)):
    """Test MySQL connectivity."""
    ok = test_connection()
    if ok:
        return {"status": "connected"}
    raise HTTPException(
        status_code=503,
        detail={"error": "connection_failed", "message": "Cannot connect to MySQL server."},
    )


def _clean_sql_from_llm(raw: str) -> str:
    """Strip markdown code fences and extra whitespace from LLM-generated SQL."""
    cleaned = raw.strip()
    # Remove ```sql ... ``` or ``` ... ```
    cleaned = re.sub(r"^```(?:sql)?\s*\n?", "", cleaned)
    cleaned = re.sub(r"\n?```\s*$", "", cleaned)
    return cleaned.strip()


def _format_results_text(result: dict) -> str:
    """Format query results as a text table for the LLM answer prompt."""
    columns = result["columns"]
    rows = result["rows"]

    if not rows:
        return "(No results)"

    # Build a simple text table
    lines = [" | ".join(columns)]
    lines.append(" | ".join("---" for _ in columns))
    for row in rows[:50]:  # Limit context to 50 rows for LLM
        line = " | ".join(str(row.get(c, "")) for c in columns)
        lines.append(line)

    if len(rows) > 50:
        lines.append(f"... ({len(rows) - 50} more rows)")

    return "\n".join(lines)


@router.post("/query", response_model=SQLQueryResponse)
async def sql_query(
    request: SQLQueryRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Process a natural language question: generate SQL, execute, and return answer."""
    database = request.database
    question = request.question.strip()

    if not question:
        raise HTTPException(
            status_code=400,
            detail={"error": "invalid_request", "message": "Question cannot be empty."},
        )

    # Ensure thread
    thread_id = await ensure_thread(db, current_user.id, request.thread_id, question)

    # Save user message
    await save_message(db, current_user.id, thread_id, "user", question)

    # Build schema context
    try:
        schema_context = build_schema_context(database)
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail={"error": "schema_error", "message": f"Cannot introspect schema '{database}': {e}"},
        )

    # Get conversation memory
    memory = await fetch_thread_memory(db, current_user.id, thread_id)
    langchain_history = _build_history(memory)

    # Step 1: Generate SQL
    try:
        raw_sql = await sql_generate_chain.ainvoke({
            "schema_context": schema_context,
            "human_input": question,
            "history": langchain_history,
        })
        generated_sql = _clean_sql_from_llm(raw_sql)
    except Exception as e:
        error_msg = f"Failed to generate SQL: {e}"
        await save_message(db, current_user.id, thread_id, "assistant", error_msg)
        raise HTTPException(
            status_code=502,
            detail={"error": "llm_error", "message": error_msg},
        )

    # Step 2: Validate SQL (read-only enforcement)
    try:
        validated_sql = validate_sql(generated_sql)
    except ValueError as e:
        error_msg = f"**Generated SQL was blocked:** {e}\n\n```sql\n{generated_sql}\n```"
        await save_message(db, current_user.id, thread_id, "assistant", error_msg)
        raise HTTPException(
            status_code=422,
            detail={"error": "sql_validation_error", "message": str(e), "sql": generated_sql},
        )

    # Step 3: Execute query
    try:
        result = execute_query(database, validated_sql)
    except (RuntimeError, ValueError) as e:
        error_msg = f"**Query execution error:**\n\n```sql\n{validated_sql}\n```\n\nError: {e}"
        await save_message(db, current_user.id, thread_id, "assistant", error_msg)
        raise HTTPException(
            status_code=422,
            detail={"error": "execution_error", "message": str(e), "sql": validated_sql},
        )

    # Step 4: Generate human-readable answer
    results_text = _format_results_text(result)
    truncated_note = ", truncated" if result["truncated"] else ""

    try:
        answer = await sql_answer_chain.ainvoke({
            "database": database,
            "sql_query": validated_sql,
            "row_count": result["row_count"],
            "truncated_note": truncated_note,
            "results_text": results_text,
            "max_rows": 500,
            "human_input": question,
            "history": langchain_history,
        })
    except Exception as e:
        # If answer generation fails, return raw results with SQL
        answer = f"Query executed successfully ({result['row_count']} rows).\n\n```sql\n{validated_sql}\n```"

    # Save assistant response (includes SQL for transparency)
    full_response = f"{answer}\n\n<details><summary>Generated SQL</summary>\n\n```sql\n{validated_sql}\n```\n\n</details>"
    await save_message(db, current_user.id, thread_id, "assistant", full_response)

    return SQLQueryResponse(
        thread_id=str(thread_id),
        database=database,
        question=question,
        generated_sql=validated_sql,
        answer=answer,
        columns=result["columns"],
        rows=result["rows"],
        row_count=result["row_count"],
        truncated=result["truncated"],
    )


@router.post("/query/stream")
async def sql_query_stream(
    request: SQLQueryRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Stream the natural-language answer after generating and executing SQL."""
    database = request.database
    question = request.question.strip()

    if not question:
        raise HTTPException(
            status_code=400,
            detail={"error": "invalid_request", "message": "Question cannot be empty."},
        )

    thread_id = await ensure_thread(db, current_user.id, request.thread_id, question)
    await save_message(db, current_user.id, thread_id, "user", question)

    # Build schema context
    try:
        schema_context = build_schema_context(database)
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail={"error": "schema_error", "message": f"Cannot introspect schema '{database}': {e}"},
        )

    memory = await fetch_thread_memory(db, current_user.id, thread_id)
    langchain_history = _build_history(memory)

    # Generate SQL
    try:
        raw_sql = await sql_generate_chain.ainvoke({
            "schema_context": schema_context,
            "human_input": question,
            "history": langchain_history,
        })
        generated_sql = _clean_sql_from_llm(raw_sql)
        validated_sql = validate_sql(generated_sql)
    except ValueError as e:
        error_msg = f"SQL blocked: {e}"
        await save_message(db, current_user.id, thread_id, "assistant", error_msg)
        raise HTTPException(status_code=422, detail={"error": "sql_validation_error", "message": str(e)})
    except Exception as e:
        error_msg = f"Failed to generate SQL: {e}"
        await save_message(db, current_user.id, thread_id, "assistant", error_msg)
        raise HTTPException(status_code=502, detail={"error": "llm_error", "message": str(e)})

    # Execute query
    try:
        result = execute_query(database, validated_sql)
    except (RuntimeError, ValueError) as e:
        error_msg = f"Query execution error: {e}"
        await save_message(db, current_user.id, thread_id, "assistant", error_msg)
        raise HTTPException(status_code=422, detail={"error": "execution_error", "message": str(e), "sql": validated_sql})

    results_text = _format_results_text(result)
    truncated_note = ", truncated" if result["truncated"] else ""

    async def event_generator():
        full_response = ""
        try:
            # First send the SQL query
            yield f"data: {json.dumps({'sql': validated_sql, 'row_count': result['row_count'], 'columns': result['columns'], 'rows': result['rows'], 'truncated': result['truncated']})}\n\n"

            # Stream the answer
            async for chunk in sql_answer_chain.astream({
                "database": database,
                "sql_query": validated_sql,
                "row_count": result["row_count"],
                "truncated_note": truncated_note,
                "results_text": results_text,
                "max_rows": 500,
                "human_input": question,
                "history": langchain_history,
            }):
                full_response += chunk
                yield f"data: {json.dumps(chunk)}\n\n"

            yield f"data: {json.dumps({'done': True, 'thread_id': str(thread_id)})}\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"
        finally:
            if full_response:
                save_content = f"{full_response}\n\n<details><summary>Generated SQL</summary>\n\n```sql\n{validated_sql}\n```\n\n</details>"
                await save_message(db, current_user.id, thread_id, "assistant", save_content)

    return StreamingResponse(event_generator(), media_type="text/event-stream")

import asyncio
import json
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models import User
from app.schemas.research_mcp import (
    ResearchMCPDigestListItem,
    ResearchMCPDigestResponse,
    ResearchMCPRequest,
)
from app.services.auth import get_current_user
from app.services.research_mcp import (
    check_rate_limit,
    get_digest_by_id,
    get_user_digests,
    save_digest,
)
from app.services.research_mcp_agent import run_research_mcp, run_research_mcp_stream

router = APIRouter()


@router.post("/research-mcp/stream")
async def research_mcp_stream(
    request: ResearchMCPRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not await check_rate_limit(db, current_user.id):
        raise HTTPException(
            status_code=429,
            detail={
                "error": "rate_limit",
                "message": f"Rate limit exceeded. Max {settings.RESEARCH_RATE_LIMIT_PER_HOUR} requests per hour.",
            },
        )

    thread_id = None
    if request.thread_id:
        try:
            thread_id = uuid.UUID(request.thread_id)
        except ValueError:
            pass

    async def event_generator():
        full_digest = ""
        search_queries: list[str] = []
        papers_count = 0
        iteration_count = 1

        try:
            async with asyncio.timeout(settings.RESEARCH_TIMEOUT_SECONDS):
                async for event in run_research_mcp_stream(
                    request.topic, current_user.email
                ):
                    if event["type"] == "status":
                        yield f"data: {json.dumps({'type': 'status', 'message': event['message']})}\n\n"
                    elif event["type"] == "content":
                        full_digest += event["text"]
                        yield f"data: {json.dumps({'type': 'content', 'text': event['text']})}\n\n"
                    elif event["type"] == "metadata":
                        search_queries = event["search_queries"]
                        papers_count = event["papers_count"]
                        iteration_count = event["iteration_count"]
        except TimeoutError:
            yield f"data: {json.dumps({'type': 'error', 'message': 'Research timed out. Please try a more specific topic.'})}\n\n"
            return
        except Exception as e:
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
            return

        if full_digest:
            try:
                digest_record = await save_digest(
                    db=db,
                    user_id=current_user.id,
                    topic=request.topic,
                    search_queries=search_queries,
                    papers_found_count=papers_count,
                    iteration_count=iteration_count,
                    digest_content=full_digest,
                    thread_id=thread_id,
                )
                yield f"data: {json.dumps({'type': 'done', 'digest_id': str(digest_record.id)})}\n\n"
            except Exception:
                yield f"data: {json.dumps({'type': 'done', 'digest_id': None})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/research-mcp", response_model=ResearchMCPDigestResponse)
async def research_mcp_run(
    request: ResearchMCPRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not await check_rate_limit(db, current_user.id):
        raise HTTPException(
            status_code=429,
            detail={
                "error": "rate_limit",
                "message": f"Rate limit exceeded. Max {settings.RESEARCH_RATE_LIMIT_PER_HOUR} requests per hour.",
            },
        )

    thread_id = None
    if request.thread_id:
        try:
            thread_id = uuid.UUID(request.thread_id)
        except ValueError:
            pass

    try:
        result = await asyncio.wait_for(
            run_research_mcp(request.topic, current_user.email),
            timeout=settings.RESEARCH_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=504,
            detail={"error": "timeout", "message": "Research timed out."},
        )
    except Exception as e:
        raise HTTPException(
            status_code=502,
            detail={"error": "research_error", "message": str(e)},
        )

    digest_record = await save_digest(
        db=db,
        user_id=current_user.id,
        topic=request.topic,
        search_queries=result.get("search_queries", []),
        papers_found_count=len(result.get("ranked_papers", [])),
        iteration_count=result.get("iteration_count", 1),
        digest_content=result.get("digest", ""),
        thread_id=thread_id,
    )

    return ResearchMCPDigestResponse(
        id=str(digest_record.id),
        topic=digest_record.topic,
        search_queries_used=result.get("search_queries", []),
        papers_found_count=digest_record.papers_found_count,
        iteration_count=digest_record.iteration_count,
        digest_content=digest_record.digest_content,
        status=digest_record.status,
        source=digest_record.source,
        created_at=digest_record.created_at,
    )


@router.get("/research-mcp/history", response_model=list[ResearchMCPDigestListItem])
async def research_mcp_history(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    digests = await get_user_digests(db, current_user.id)
    return [
        ResearchMCPDigestListItem(
            id=str(d.id),
            topic=d.topic,
            papers_found_count=d.papers_found_count,
            status=d.status,
            source=d.source,
            created_at=d.created_at,
        )
        for d in digests
    ]


@router.get("/research-mcp/{digest_id}", response_model=ResearchMCPDigestResponse)
async def get_research_mcp_digest(
    digest_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        did = uuid.UUID(digest_id)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail={"error": "invalid_id", "message": "Invalid digest ID"},
        )

    digest = await get_digest_by_id(db, did, current_user.id)
    if not digest:
        raise HTTPException(
            status_code=404,
            detail={"error": "not_found", "message": "Digest not found"},
        )

    queries = []
    if digest.search_queries_used:
        try:
            queries = json.loads(digest.search_queries_used)
        except json.JSONDecodeError:
            queries = []

    return ResearchMCPDigestResponse(
        id=str(digest.id),
        topic=digest.topic,
        search_queries_used=queries,
        papers_found_count=digest.papers_found_count,
        iteration_count=digest.iteration_count,
        digest_content=digest.digest_content,
        status=digest.status,
        source=digest.source,
        created_at=digest.created_at,
    )

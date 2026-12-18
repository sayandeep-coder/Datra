"""Sidebar history + persisted transcripts + the streaming message endpoint."""
from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse

from backend.dependencies import Container, current_admin, get_container
from backend.schemas.api import (ConversationCreate, ConversationList, ConversationOut, ConversationPatch, MessageList, RunReference,
                                 StreamRequest)
from backend.schemas.errors import ERROR_RESPONSES, ApiError
from backend.services.sse import SSE_HEADERS

router = APIRouter(prefix="/api/v1/conversations", tags=["conversations"], dependencies=[Depends(current_admin)], responses=ERROR_RESPONSES)

_SSE_OK = {200: {"model": RunReference, "description": "text/event-stream (events: run.started, progress, answer.delta, artifact, run.completed | run.error | run.cancelled). "
                                "If client_request_id was already completed the response is application/json (RunReference).",
                 "content": {"text/event-stream": {"schema": {"type": "string"}}}}}


@router.get("", response_model=ConversationList)
def list_conversations(limit: int = Query(30, ge=1, le=100), cursor: Optional[str] = Query(None, max_length=200),
                       q: Optional[str] = Query(None, max_length=100), archived: bool = False, c: Container = Depends(get_container)):
    items, nxt = c.history.list(limit, cursor, q, archived)
    return {"items": items, "next_cursor": nxt}


@router.post("", response_model=ConversationOut, status_code=201)
def create_conversation(body: ConversationCreate, c: Container = Depends(get_container)):
    return c.history.create(body.title)


@router.get("/{conversation_id}", response_model=ConversationOut)
def get_conversation(conversation_id: uuid.UUID, c: Container = Depends(get_container)):
    return c.history.get(str(conversation_id))


@router.patch("/{conversation_id}", response_model=ConversationOut)
def patch_conversation(conversation_id: uuid.UUID, body: ConversationPatch, c: Container = Depends(get_container)):
    return c.history.patch(str(conversation_id), body.title, body.archived)


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: uuid.UUID, confirm: bool = False, c: Container = Depends(get_container)):
    c.history.delete(str(conversation_id), confirm)
    return Response(status_code=204)


@router.get("/{conversation_id}/messages", response_model=MessageList)
def list_messages(conversation_id: uuid.UUID, after: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200), c: Container = Depends(get_container)):
    items, nxt = c.history.messages(str(conversation_id), after, limit)
    return {"items": items, "next_cursor": nxt}


@router.post("/{conversation_id}/messages/stream", response_model=None, responses=_SSE_OK)
async def stream_message(conversation_id: uuid.UUID, body: StreamRequest, request: Request, c: Container = Depends(get_container)):
    if c.intelligence is None:
        raise ApiError(503, "intelligence_unavailable", "The AI engine is not available right now.", headers={"Retry-After": "30"})
    if not c.query_limiter.hit("admin"):
        raise ApiError(429, "rate_limited", "Too many questions in a short time. Please wait a moment.",
                       headers={"Retry-After": str(c.query_limiter.retry_after("admin"))})
    res, text = await run_in_threadpool(c.chat.begin, str(conversation_id), body.message, str(body.client_request_id))
    if res.kind == "not_found":
        raise ApiError(404, "not_found", "The requested conversation was not found.")
    if res.kind == "key_mismatch":
        raise ApiError(409, "idempotency_key_reused", "This client_request_id was already used with a different message.")
    if res.kind == "busy":
        raise ApiError(409, "conversation_busy", "Another run is active in this conversation.", {"run_id": res.run["id"]})
    run = res.run
    if res.kind == "existing":
        if run["status"] == "running":
            raise ApiError(409, "run_in_progress", "This request is already running.", {"run_id": run["id"]})
        ref = RunReference(run_id=run["id"], status=run["status"], user_message_id=run["user_message_id"],
                           assistant_message_id=run["assistant_message_id"], retrieve=f"GET /api/v1/runs/{run['id']}")
        return JSONResponse(ref.model_dump(mode="json"))  # no new paid run; outcome retrievable from the saved run/messages
    return StreamingResponse(c.chat.stream(run, text, request), media_type="text/event-stream", headers=SSE_HEADERS)

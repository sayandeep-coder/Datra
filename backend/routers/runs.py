"""Durable run status (reconnect/recovery) and cancellation."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from backend.dependencies import Container, current_admin, get_container
from backend.repositories.base import TERMINAL_RUN
from backend.schemas.api import RunOut
from backend.schemas.errors import ERROR_RESPONSES, not_found
from backend.services.sse import message_view

router = APIRouter(prefix="/api/v1/runs", tags=["runs"], dependencies=[Depends(current_admin)], responses=ERROR_RESPONSES)


def _view(c: Container, run: dict) -> dict:
    out = {k: run.get(k) for k in ("id", "conversation_id", "status", "cancel_requested", "user_message_id", "assistant_message_id",
                                   "error_code", "created_at", "finished_at", "usage")}
    if run["status"] in TERMINAL_RUN:
        m = c.repo.get_message(run["assistant_message_id"])
        out["assistant_message"] = message_view(m) if m else None
    return out


@router.get("/{run_id}", response_model=RunOut)
def get_run(run_id: uuid.UUID, c: Container = Depends(get_container)):
    run = c.chat.get_run(str(run_id))
    if not run:
        raise not_found("run")
    return _view(c, run)


@router.post("/{run_id}/cancel", response_model=RunOut, responses={202: {"model": RunOut, "description": "Cancellation requested; the run is still stopping."}})
async def cancel_run(run_id: uuid.UUID, c: Container = Depends(get_container)):
    run = await run_in_threadpool(c.chat.cancel, str(run_id))
    if not run:
        raise not_found("run")
    body = RunOut.model_validate(_view(c, run)).model_dump(mode="json")
    return JSONResponse(body, status_code=200 if run["status"] in TERMINAL_RUN else 202)

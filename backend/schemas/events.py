"""Typed payloads of the SSE events (the `data` member of each frame). Published in the OpenAPI components for Phase 4 codegen.

Frame layout (one per event):   event: <name>\\nid: <seq>\\ndata: {"seq": n, "event": "<name>", "run_id": "...", "data": {...}}\\n\\n
Heartbeats are SSE comments (": heartbeat") and carry no data.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel

from intelligence.schemas import ResponseEnvelope


class SidebarUpdate(BaseModel):
    id: uuid.UUID
    title: str
    last_message_at: datetime
    updated_at: datetime


class RunStartedData(BaseModel):
    run_id: uuid.UUID
    conversation_id: uuid.UUID
    user_message_id: uuid.UUID
    assistant_message_id: uuid.UUID


class ProgressData(BaseModel):
    stage: Literal["planning", "querying_data", "analysing", "retrieving_context", "verifying"]
    label: str
    state: Literal["started", "done"]


class AnswerDeltaData(BaseModel):
    """A fragment of the ALREADY VERIFIED and committed answer (whole words; concatenation == response.answer). Not provider tokens."""
    run_id: uuid.UUID
    message_id: uuid.UUID
    text: str
    source: Literal["verified_answer"]


class ArtifactData(BaseModel):
    """One validated chart/table. `id` is stable: it is identical in GET .../messages (artifacts[]) after a reload."""
    run_id: uuid.UUID
    message_id: uuid.UUID
    id: str
    kind: Literal["chart", "table"]
    spec: dict[str, Any]  # ChartSpec | TableData (Phase 2 schemas)


class RunCompletedData(BaseModel):
    run_id: uuid.UUID
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    status: Literal["ok", "no_data", "clarification", "unsupported"]
    response: ResponseEnvelope  # the committed Phase 2 envelope
    conversation: SidebarUpdate


class RunErrorData(BaseModel):
    run_id: uuid.UUID
    code: str
    message: str
    retryable: bool
    message_id: Optional[uuid.UUID] = None
    conversation: Optional[SidebarUpdate] = None


class RunCancelledData(BaseModel):
    run_id: uuid.UUID
    message_id: uuid.UUID
    status: Literal["cancelled"]


EVENT_DATA = {"run.started": RunStartedData, "progress": ProgressData, "answer.delta": AnswerDeltaData, "artifact": ArtifactData,
              "run.completed": RunCompletedData, "run.error": RunErrorData, "run.cancelled": RunCancelledData}


class StreamEventFrame(BaseModel):
    """The JSON carried by every SSE `data:` line."""
    seq: int
    event: Literal["run.started", "progress", "answer.delta", "artifact", "run.completed", "run.error", "run.cancelled"]
    run_id: uuid.UUID
    data: dict[str, Any]

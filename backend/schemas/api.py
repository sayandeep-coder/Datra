"""Request/response schemas for /api/v1. Chat responses reuse the Phase 2 ResponseEnvelope unchanged."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from intelligence.schemas import ResponseEnvelope

MessageStatus = Literal["pending", "complete", "failed", "cancelled", "interrupted"]
RunStatus = Literal["running", "completed", "failed", "cancelled", "interrupted"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginRequest(Strict):
    username: str = Field(default="", max_length=128)
    password: str = Field(min_length=1, max_length=256)


class SessionOut(BaseModel):
    authenticated: bool
    csrf_token: Optional[str] = None
    expires_in: Optional[int] = None


class ConversationCreate(Strict):
    title: Optional[str] = Field(default=None, max_length=200)

    @field_validator("title")
    @classmethod
    def _t(cls, v):
        v = (v or "").strip()
        return v or None


class ConversationPatch(Strict):
    title: Optional[str] = Field(default=None, max_length=200)
    archived: Optional[bool] = None

    @model_validator(mode="after")
    def _any(self):
        if self.title is None and self.archived is None:
            raise ValueError("provide title and/or archived")
        if self.title is not None and not self.title.strip():
            raise ValueError("title must not be blank")
        return self


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime
    last_message_at: datetime
    archived_at: Optional[datetime] = None


class ConversationList(BaseModel):
    items: list[ConversationOut]
    next_cursor: Optional[str] = None


class Artifact(BaseModel):
    id: str
    kind: Literal["chart", "table"]
    spec: dict[str, Any]


class MessageOut(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    sequence: int
    role: Literal["user", "assistant"]
    text: str
    status: MessageStatus
    response: Optional[ResponseEnvelope] = None  # the Phase 2 envelope, exactly as persisted (typed, so clients can codegen it)
    artifacts: list[Artifact] = Field(default_factory=list)  # same ids/specs the stream emitted
    run_id: Optional[uuid.UUID] = None
    created_at: datetime


class MessageList(BaseModel):
    items: list[MessageOut]
    next_cursor: Optional[int] = None  # pass as ?after=<value> for the next page (null = end)


class StreamRequest(Strict):
    message: str = Field(min_length=1, max_length=600)
    client_request_id: uuid.UUID

    @field_validator("message")
    @classmethod
    def _m(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("message must not be blank")
        return v


class RunOut(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    status: RunStatus
    cancel_requested: bool = False
    user_message_id: uuid.UUID
    assistant_message_id: uuid.UUID
    error_code: Optional[str] = None
    created_at: datetime
    finished_at: Optional[datetime] = None
    usage: Optional[dict[str, Any]] = None
    assistant_message: Optional[MessageOut] = None  # present once the run is terminal


class RunReference(BaseModel):
    """Returned (HTTP 200, application/json) instead of a stream when client_request_id was already used."""
    run_id: uuid.UUID
    status: RunStatus
    user_message_id: uuid.UUID
    assistant_message_id: uuid.UUID
    retrieve: str  # e.g. GET /api/v1/runs/{run_id}

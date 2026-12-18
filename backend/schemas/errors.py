"""Consistent error objects: {"error": {"code", "message", "request_id"}}. Messages are human-safe (no internals)."""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: Optional[str] = None
    details: Optional[dict] = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None, headers: dict | None = None):
        super().__init__(code)
        self.status, self.code, self.message, self.details, self.headers = status, code, message, details, headers or {}


def not_found(what: str = "resource") -> ApiError:
    return ApiError(404, "not_found", f"The requested {what} was not found.")


ERROR_RESPONSES = {k: {"model": ErrorResponse} for k in (400, 401, 403, 404, 409, 413, 422, 429, 503)}

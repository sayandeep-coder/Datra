"""Exception handlers: every failure becomes {"error": {"code", "message", "request_id"}} with a safe, generic message."""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.repositories.base import RepositoryError
from backend.schemas.errors import ApiError

log = logging.getLogger("datra.backend")

_HTTP_CODES = {400: "bad_request", 401: "not_authenticated", 403: "forbidden", 404: "not_found", 405: "method_not_allowed", 413: "payload_too_large"}


def _rid(request: Request) -> str:
    return getattr(request.state, "request_id", None) or request.scope.get("state", {}).get("request_id", "")


def _body(request: Request, status: int, code: str, message: str, details=None, headers=None) -> JSONResponse:
    err = {"code": code, "message": message, "request_id": _rid(request)}
    if details:
        err["details"] = details
    return JSONResponse({"error": err}, status_code=status, headers=headers or {})


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api(request: Request, exc: ApiError):
        return _body(request, exc.status, exc.code, exc.message, exc.details, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        # field paths and error types only: submitted values are never echoed back
        fields = [{"field": ".".join(str(p) for p in e["loc"] if p != "body"), "type": e["type"]} for e in exc.errors()[:10]]
        return _body(request, 422, "validation_error", "The request is not valid.", {"fields": fields})

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        code = _HTTP_CODES.get(exc.status_code, "http_error")
        return _body(request, exc.status_code, code, "The request could not be processed.", headers=getattr(exc, "headers", None))

    @app.exception_handler(RepositoryError)
    async def _repo(request: Request, exc: RepositoryError):
        log.error("persistence error: %s", exc.code)
        return _body(request, 503, "dependency_unavailable", "The data store is temporarily unavailable. Please retry.", headers={"Retry-After": "5"})

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        log.error("unhandled error: %s", type(exc).__name__)  # class only: no message, SQL, payload or traceback in logs
        return _body(request, 500, "internal_error", "An unexpected error occurred.")

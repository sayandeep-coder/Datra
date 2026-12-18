"""Liveness (always minimal) and readiness (detailed status only for the signed-in administrator)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from backend.auth import COOKIE_NAME
from backend.dependencies import Container, get_container

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def live():
    return {"status": "ok"}


@router.get("/ready")
def ready(request: Request, c: Container = Depends(get_container)):
    try:
        db = bool(c.repo.ping())
    except Exception:
        db = False
    ai = c.intelligence is not None
    ok = db and ai and bool(c.auth and c.auth.configured)
    body: dict = {"status": "ready" if ok else "degraded"}
    if c.auth and c.auth.session(request.cookies.get(COOKIE_NAME)):
        body["checks"] = {"database": db, "intelligence": ai, "auth_configured": bool(c.auth.configured),
                          "intelligence_note": c.intelligence_error or None}
    return JSONResponse(body, status_code=200 if ok else 503)

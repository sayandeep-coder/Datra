"""Single-admin session endpoints: login, logout, session status. No sign-up, roles or profiles."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from backend.auth import COOKIE_NAME
from backend.dependencies import Container, current_admin, get_container
from backend.schemas.api import LoginRequest, SessionOut
from backend.schemas.errors import ERROR_RESPONSES, ApiError

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _client(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/login", response_model=SessionOut, responses=ERROR_RESPONSES)
def login(body: LoginRequest, request: Request, response: Response, c: Container = Depends(get_container)):
    if not c.auth or not c.auth.configured:
        raise ApiError(503, "auth_not_configured", "Administrator sign-in is not configured on the server.")
    key = _client(request)
    if not c.auth.limiter.allowed(key):
        raise ApiError(429, "too_many_attempts", "Too many sign-in attempts. Try again later.",
                       headers={"Retry-After": str(c.auth.limiter.retry_after(key))})
    out = c.auth.login(body.password, body.username)
    if out is None:
        c.auth.limiter.hit(key)  # only failures count
        raise ApiError(401, "invalid_credentials", "Incorrect username or password.")
    c.auth.limiter.clear(key)
    token, csrf = out
    s = c.settings
    response.set_cookie(COOKIE_NAME, token, max_age=s.session_ttl_s, httponly=True, secure=s.cookie_secure, samesite=s.cookie_samesite, path="/")
    return SessionOut(authenticated=True, csrf_token=csrf, expires_in=s.session_ttl_s)


@router.post("/logout", status_code=204, responses=ERROR_RESPONSES)
def logout(request: Request, response: Response, _: dict = Depends(current_admin), c: Container = Depends(get_container)):
    c.auth.logout(request.cookies.get(COOKIE_NAME))
    response.delete_cookie(COOKIE_NAME, path="/")
    response.status_code = 204


@router.get("/session", response_model=SessionOut)
def session(request: Request, c: Container = Depends(get_container)):
    s = c.auth.session(request.cookies.get(COOKIE_NAME)) if c.auth else None
    if not s:
        return SessionOut(authenticated=False)
    return SessionOut(authenticated=True, csrf_token=s["csrf"], expires_in=s["expires_in"])

"""Dependency container and the admin-access dependency."""
from __future__ import annotations

import hmac
from dataclasses import dataclass, field
from typing import Optional

from fastapi import Depends, Request

from backend.auth import COOKIE_NAME, AuthService, RateLimiter
from backend.config import Settings
from backend.schemas.errors import ApiError

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass
class Container:
    settings: Settings
    repo: object = None
    intelligence: object = None
    intelligence_error: str = ""
    chat: object = None
    history: object = None
    auth: Optional[AuthService] = None
    query_limiter: Optional[RateLimiter] = None
    extra: dict = field(default_factory=dict)


def get_container(request: Request) -> Container:
    return request.app.state.container


async def current_admin(request: Request, c: Container = Depends(get_container)) -> dict:
    """The single configured administrator. Cookie session + (for mutations) a matching CSRF header."""
    sess = c.auth.session(request.cookies.get(COOKIE_NAME)) if c.auth else None
    if sess is None:
        raise ApiError(401, "not_authenticated", "Sign in to continue.")
    if request.method not in SAFE_METHODS:
        token = request.headers.get("x-csrf-token", "")
        if not token or not hmac.compare_digest(token, sess["csrf"]):
            raise ApiError(403, "csrf_failed", "Missing or invalid CSRF token.")
    return sess

"""Datra API (Phase 3). Run:  uvicorn backend.main:create_app --factory --workers 1   (single worker: see README).

Modular monolith: routers validate and delegate to services; services use repositories (PostgreSQL schema datra_app) and the
Phase 2 LangGraph agent. Dependencies can be injected for tests: create_app(settings, repo=..., intelligence=...).
"""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend import errors
from backend.auth import AuthService, RateLimiter
from backend.config import Settings, load_settings
from backend.dependencies import Container
from backend.middleware.context import OriginGuard, RequestContext
from backend.routers import auth, conversations, health, runs
from backend.services.chat import ChatService
from backend.services.history import HistoryService

log = logging.getLogger("datra.backend")
API_VERSION = "1.0.0"


def _build_repo(settings: Settings):
    if settings.store == "memory":
        from backend.repositories.memory import InMemoryChatRepository

        log.warning("BACKEND_STORE=memory: chat history is NOT persisted")
        return InMemoryChatRepository()
    from backend.repositories.postgres import PostgresChatRepository
    from database.connection import get_connection

    return PostgresChatRepository(lambda: get_connection(env_var="CHAT_DATABASE_URL", fallback="DATABASE_URL"), settings.chat_schema, settings.pool_size)


def _warm_up(intel) -> None:
    """Open the HTTPS connection to the model provider in the background so the first question does not pay the
    TLS handshake. Unauthenticated, sends no data and no model call is made; failures are ignored."""
    session = getattr(getattr(getattr(intel, "agent", None), "llm", None), "session", None)
    if session is None:
        return

    def go():
        try:
            session.get("https://api.anthropic.com/", timeout=5)
        except Exception:
            pass

    threading.Thread(target=go, name="datra-warmup", daemon=True).start()


def create_app(settings: Optional[Settings] = None, *, repo=None, intelligence=None, auth_service: Optional[AuthService] = None,
               query_limiter: Optional[RateLimiter] = None) -> FastAPI:
    settings = settings or load_settings()
    c = Container(settings=settings, repo=repo, intelligence=intelligence)
    c.auth = auth_service or AuthService(settings.admin_password_hash, settings.session_secret, settings.session_ttl_s,
                                         RateLimiter(settings.login_max_failures, settings.login_window_s),
                                         username=settings.admin_username)
    c.query_limiter = query_limiter or RateLimiter(settings.query_rate_per_min, 60.0)

    def wire() -> None:
        c.history = HistoryService(c.repo, c.intelligence, settings.default_title)
        c.chat = ChatService(c.repo, c.intelligence, settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if c.repo is None:
            c.repo = _build_repo(settings)
        if c.intelligence is None:
            from backend.services.intelligence import IntelligenceUnavailable, build_live_intelligence

            try:
                c.intelligence = build_live_intelligence()
            except IntelligenceUnavailable as exc:
                c.intelligence_error = str(exc)
                log.warning("AI engine unavailable: %s", exc)
            except Exception as exc:
                from database.connection import safe_error

                c.intelligence_error = safe_error(exc)
                log.warning("AI engine unavailable: %s", c.intelligence_error)
        wire()
        _warm_up(c.intelligence)
        try:
            n = c.chat.recover()
            if n:
                log.warning("marked %d orphaned run(s) as interrupted", n)
        except Exception as exc:
            log.warning("startup recovery skipped: %s", type(exc).__name__)
        yield
        c.chat.shutdown()

    app = FastAPI(
        title="Datra API", version=API_VERSION, lifespan=lifespan,
        description="Single-administrator backend for Datra's conversational BI. Chat responses use the Phase 2 ResponseEnvelope.",
        docs_url="/docs" if settings.docs_enabled else None, redoc_url=None,
        openapi_url="/openapi.json" if settings.docs_enabled else None)
    app.state.container = c
    if c.repo is not None and c.intelligence is not None:  # fully injected (tests): no lifespan work needed
        wire()
    errors.install(app)
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_credentials=True,
                       allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"], allow_headers=["Content-Type", "X-CSRF-Token", "X-Request-ID"],
                       expose_headers=["X-Request-ID", "Retry-After"], max_age=600)
    app.add_middleware(OriginGuard, allowed_origins=settings.cors_origins)
    app.add_middleware(RequestContext, max_body_bytes=settings.max_body_bytes)
    for r in (health.router, auth.router, conversations.router, runs.router):
        app.include_router(r)

    def openapi() -> dict:
        if app.openapi_schema:
            return app.openapi_schema
        from fastapi.openapi.utils import get_openapi

        from backend.schemas.events import EVENT_DATA, StreamEventFrame

        spec = get_openapi(title=app.title, version=app.version, description=app.description, routes=app.routes)
        comps = spec.setdefault("components", {}).setdefault("schemas", {})
        for model in (*EVENT_DATA.values(), StreamEventFrame):  # SSE payload types are not route models: publish them explicitly
            schema = model.model_json_schema(ref_template="#/components/schemas/{model}")
            comps.update(schema.pop("$defs", {}))
            comps[model.__name__] = schema
        spec["info"]["x-sse-events"] = {k: v.__name__ for k, v in EVENT_DATA.items()}
        app.openapi_schema = spec
        return spec

    app.openapi = openapi  # type: ignore[method-assign]
    return app

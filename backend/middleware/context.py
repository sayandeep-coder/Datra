"""Pure-ASGI middleware (BaseHTTPMiddleware is avoided: it interferes with streaming and disconnect handling).

RequestContext: request id (honours a sane inbound X-Request-ID), security headers, body-size cap, and SAFE access logs
(method, path without query string, status, duration, request id; never bodies, cookies, headers or query values).
OriginGuard: rejects mutations whose Origin header is present but not an allowed frontend origin (CSRF defence in depth).
"""
from __future__ import annotations

import json
import logging
import re
import time
import uuid

log = logging.getLogger("datra.access")
_RID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
MUTATING = {"POST", "PUT", "PATCH", "DELETE"}


class _BodyTooLarge(Exception):
    pass


def _headers(scope) -> dict:
    return {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}


async def _send_json(send, status: int, code: str, message: str, rid: str):
    body = json.dumps({"error": {"code": code, "message": message, "request_id": rid}}).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                            (b"x-request-id", rid.encode()), (b"cache-control", b"no-store")]})
    await send({"type": "http.response.body", "body": body})


class RequestContext:
    def __init__(self, app, max_body_bytes: int = 16_384):
        self.app, self.max_body = app, max_body_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        h = _headers(scope)
        rid = h.get("x-request-id", "")
        rid = rid if _RID.match(rid) else uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = rid
        t0, status = time.perf_counter(), 500
        started = False

        if scope["method"] in MUTATING:
            try:
                too_big = int(h.get("content-length", "0")) > self.max_body
            except ValueError:
                too_big = True
            if too_big:
                await _send_json(send, 413, "payload_too_large", "The request body is too large.", rid)
                log.info("%s %s -> 413 [%s]", scope["method"], scope["path"], rid)
                return
            seen = 0

            async def guarded_receive():
                nonlocal seen
                msg = await receive()
                if msg["type"] == "http.request":
                    seen += len(msg.get("body", b""))
                    if seen > self.max_body:  # chunked bodies without a Content-Length
                        raise _BodyTooLarge()
                return msg
        else:
            guarded_receive = receive

        async def send_wrapper(message):
            nonlocal status, started
            if message["type"] == "http.response.start":
                started, status = True, message["status"]
                hdrs = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"server"]
                names = {k.lower() for k, _ in hdrs}
                extra = [(b"x-request-id", rid.encode()), (b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"no-referrer"),
                         (b"x-frame-options", b"DENY")]
                if scope["path"].startswith("/api/") or scope["path"].startswith("/health"):
                    extra += [(b"cache-control", b"no-store"), (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'")]
                message = {**message, "headers": hdrs + [e for e in extra if e[0] not in names]}
            await send(message)

        try:
            await self.app(scope, guarded_receive, send_wrapper)
        except _BodyTooLarge:
            status = 413
            if not started:
                await _send_json(send, 413, "payload_too_large", "The request body is too large.", rid)
        finally:
            log.info("%s %s -> %s in %d ms [%s]", scope["method"], scope["path"], status, int((time.perf_counter() - t0) * 1000), rid)


class OriginGuard:
    def __init__(self, app, allowed_origins: tuple):
        self.app, self.allowed = app, {o.rstrip("/") for o in allowed_origins}

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] in MUTATING:
            origin = _headers(scope).get("origin")
            if origin is not None and origin.rstrip("/") not in self.allowed:
                rid = scope.get("state", {}).get("request_id", uuid.uuid4().hex)
                return await _send_json(send, 403, "origin_not_allowed", "Cross-origin request refused.", rid)
        await self.app(scope, receive, send)

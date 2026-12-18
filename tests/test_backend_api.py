import uuid

import pytest
from fastapi.testclient import TestClient

from intelligence.schemas import ResponseEnvelope
from tests.backend_helpers import ORIGIN, PASSWORD, Admin, FakeIntelligence, make_app, make_settings

PROTECTED = [("GET", "/api/v1/conversations"), ("POST", "/api/v1/conversations"), ("GET", f"/api/v1/conversations/{uuid.uuid4()}"),
             ("PATCH", f"/api/v1/conversations/{uuid.uuid4()}"), ("DELETE", f"/api/v1/conversations/{uuid.uuid4()}?confirm=true"),
             ("GET", f"/api/v1/conversations/{uuid.uuid4()}/messages"), ("POST", f"/api/v1/conversations/{uuid.uuid4()}/messages/stream"),
             ("GET", f"/api/v1/runs/{uuid.uuid4()}"), ("POST", f"/api/v1/runs/{uuid.uuid4()}/cancel"), ("POST", "/api/v1/auth/logout")]


# ------------------------------------------------------------------ authentication (single admin)
@pytest.mark.parametrize("method,path", PROTECTED)
def test_every_protected_route_rejects_anonymous_requests(method, path):
    app, _, _ = make_app()
    r = TestClient(app).request(method, path, json={} if method in ("POST", "PATCH") else None)
    assert r.status_code == 401 and r.json()["error"]["code"] == "not_authenticated"


def test_login_success_sets_httponly_cookie_and_session_status():
    app, _, _ = make_app(cookie_secure=True)
    c = TestClient(app)
    r = c.post("/api/v1/auth/login", json={"password": PASSWORD})
    assert r.status_code == 200 and r.json()["authenticated"] and r.json()["csrf_token"]
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "secure" in sc and "samesite=lax" in sc and "datra_session=" in sc
    assert "datra_session" not in r.text  # the session token is never in a JSON body or URL
    anon = TestClient(app).get("/api/v1/auth/session").json()
    assert anon == {"authenticated": False, "csrf_token": None, "expires_in": None}


def test_wrong_password_is_rejected_without_a_cookie_and_throttled():
    app, _, _ = make_app(login_max_failures=3)
    c = TestClient(app)
    for _ in range(3):
        r = c.post("/api/v1/auth/login", json={"password": "wrong"})
        assert r.status_code == 401 and "set-cookie" not in r.headers
    r = c.post("/api/v1/auth/login", json={"password": PASSWORD})  # even the right password is refused while throttled
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1 and r.json()["error"]["code"] == "too_many_attempts"


def test_successful_login_resets_the_failure_counter():
    app, _, _ = make_app(login_max_failures=3)
    c = TestClient(app)
    c.post("/api/v1/auth/login", json={"password": "x"})
    c.post("/api/v1/auth/login", json={"password": "x"})
    assert c.post("/api/v1/auth/login", json={"password": PASSWORD}).status_code == 200
    for _ in range(2):
        assert c.post("/api/v1/auth/login", json={"password": "x"}).status_code == 401


def test_login_unavailable_when_admin_not_configured():
    from backend.main import create_app
    from backend.repositories.memory import InMemoryChatRepository

    app = create_app(make_settings(admin_password_hash="", session_secret=""), repo=InMemoryChatRepository(), intelligence=FakeIntelligence())
    r = TestClient(app).post("/api/v1/auth/login", json={"password": "anything"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "auth_not_configured"


def test_logout_destroys_the_server_side_session():
    app, _, _ = make_app()
    a = Admin(app)
    assert a.client.get("/api/v1/conversations").status_code == 200
    assert a.client.post("/api/v1/auth/logout", headers=a.h).status_code == 204
    assert a.client.get("/api/v1/conversations").status_code == 401


def test_forged_or_tampered_cookie_is_rejected():
    app, _, _ = make_app()
    a = Admin(app)
    cookie = a.client.cookies.get("datra_session")
    other = TestClient(app)
    other.cookies.set("datra_session", cookie[:-3] + ("aaa" if not cookie.endswith("aaa") else "bbb"))
    assert other.get("/api/v1/conversations").status_code == 401
    other.cookies.set("datra_session", "forged.session")
    assert other.get("/api/v1/conversations").status_code == 401


def test_session_expires():
    import time

    app, _, _ = make_app(session_ttl_s=1)
    a = Admin(app)
    assert a.client.get("/api/v1/conversations").status_code == 200
    time.sleep(1.2)
    assert a.client.get("/api/v1/conversations").status_code == 401


def test_csrf_token_and_origin_are_required_for_mutations():
    app, _, _ = make_app()
    a = Admin(app)
    r = a.client.post("/api/v1/conversations", json={}, headers={"Origin": ORIGIN})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"
    r = a.client.post("/api/v1/conversations", json={}, headers={"Origin": ORIGIN, "X-CSRF-Token": "nope"})
    assert r.status_code == 403
    r = a.client.post("/api/v1/conversations", json={}, headers={"Origin": "https://evil.example", "X-CSRF-Token": a.csrf})
    assert r.status_code == 403 and r.json()["error"]["code"] == "origin_not_allowed"
    assert a.client.post("/api/v1/conversations", json={}, headers={"X-CSRF-Token": a.csrf}).status_code == 201  # non-browser client, no Origin
    assert a.client.get("/api/v1/conversations").status_code == 200  # reads need no CSRF header


def test_cors_allows_only_configured_origins():
    app, _, _ = make_app()
    c = TestClient(app)
    ok = c.options("/api/v1/conversations", headers={"Origin": ORIGIN, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-csrf-token,content-type"})
    assert ok.headers.get("access-control-allow-origin") == ORIGIN and ok.headers.get("access-control-allow-credentials") == "true"
    bad = c.options("/api/v1/conversations", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in bad.headers


# ------------------------------------------------------------------ conversations / sidebar
def test_create_list_get_rename_archive_restore_delete():
    app, _, _ = make_app()
    a = Admin(app)
    cid = a.new_chat()
    got = a.client.get(f"/api/v1/conversations/{cid}").json()
    assert got["title"] == "New chat" and got["archived_at"] is None
    r = a.client.patch(f"/api/v1/conversations/{cid}", json={"title": "  Delivery review  "}, headers=a.h)
    assert r.json()["title"] == "Delivery review"
    assert a.client.patch(f"/api/v1/conversations/{cid}", json={"archived": True}, headers=a.h).json()["archived_at"]
    assert a.client.get("/api/v1/conversations").json()["items"] == []
    arch = a.client.get("/api/v1/conversations?archived=true").json()["items"]
    assert [x["id"] for x in arch] == [cid]
    assert a.client.patch(f"/api/v1/conversations/{cid}", json={"archived": False}, headers=a.h).json()["archived_at"] is None
    assert len(a.client.get("/api/v1/conversations").json()["items"]) == 1
    assert a.client.delete(f"/api/v1/conversations/{cid}", headers=a.h).status_code == 400  # needs ?confirm=true
    assert a.client.delete(f"/api/v1/conversations/{cid}?confirm=true", headers=a.h).status_code == 204
    assert a.client.get(f"/api/v1/conversations/{cid}").status_code == 404


def test_sidebar_orders_by_last_activity_and_paginates_with_a_stable_cursor():
    app, _, _ = make_app()
    a = Admin(app)
    ids = [a.new_chat(f"chat {i}") for i in range(5)]
    a.ask(ids[0], "bump the oldest chat")  # activity moves chat 0 to the top
    first = a.client.get("/api/v1/conversations?limit=2").json()
    assert first["items"][0]["id"] == ids[0] and first["next_cursor"]
    seen = [x["id"] for x in first["items"]]
    cur = first["next_cursor"]
    while cur:
        page = a.client.get(f"/api/v1/conversations?limit=2&cursor={cur}").json()
        seen += [x["id"] for x in page["items"]]
        cur = page["next_cursor"]
    assert len(seen) == 5 and len(set(seen)) == 5 and set(seen) == set(ids)
    assert seen[1:] == list(reversed(ids[1:]))  # untouched chats stay newest-created first
    assert "messages" not in first["items"][0] and "text" not in first["items"][0]  # metadata only, no transcripts


def test_bad_cursor_and_search():
    app, _, _ = make_app()
    a = Admin(app)
    a.new_chat("Revenue by category")
    cid = a.new_chat("Other")
    a.ask(cid, "How many late orders in March?")
    assert a.client.get("/api/v1/conversations?cursor=garbage").json()["error"]["code"] == "bad_cursor"
    assert [x["title"] for x in a.client.get("/api/v1/conversations?q=revenue").json()["items"]] == ["Revenue by category"]
    assert [x["id"] for x in a.client.get("/api/v1/conversations?q=late%20orders").json()["items"]] == [cid]  # sanitized message text
    assert a.client.get("/api/v1/conversations?q=" + "x" * 101).status_code == 422


def test_auto_title_from_first_question_and_manual_title_is_never_overwritten():
    app, _, _ = make_app()
    a = Admin(app)
    c1 = a.new_chat()
    a.ask(c1, "What was the average delivery time in October 2024 across all of our areas and stores combined?")
    t = a.client.get(f"/api/v1/conversations/{c1}").json()["title"]
    assert t.endswith("…") and len(t) <= 61 and t.startswith("What was the average delivery time")
    a.ask(c1, "second question")
    assert a.client.get(f"/api/v1/conversations/{c1}").json()["title"] == t  # only the first question titles a chat
    c2 = a.new_chat()
    a.client.patch(f"/api/v1/conversations/{c2}", json={"title": "My title"}, headers=a.h)
    a.ask(c2, "first question here")
    assert a.client.get(f"/api/v1/conversations/{c2}").json()["title"] == "My title"
    c3 = a.new_chat("Given at creation")
    a.ask(c3, "something else")
    assert a.client.get(f"/api/v1/conversations/{c3}").json()["title"] == "Given at creation"


def test_unknown_ids_invalid_uuids_and_invalid_payloads():
    app, _, _ = make_app()
    a = Admin(app)
    missing = uuid.uuid4()
    assert a.client.get(f"/api/v1/conversations/{missing}").status_code == 404
    assert a.client.get(f"/api/v1/conversations/{missing}/messages").status_code == 404
    assert a.client.get(f"/api/v1/runs/{missing}").status_code == 404
    assert a.client.post(f"/api/v1/runs/{missing}/cancel", headers=a.h).status_code == 404
    assert a.client.patch(f"/api/v1/conversations/{missing}", json={"title": "x"}, headers=a.h).status_code == 404
    assert a.client.delete(f"/api/v1/conversations/{missing}?confirm=true", headers=a.h).status_code == 404
    body = {"message": "hi", "client_request_id": str(uuid.uuid4())}
    assert a.client.post(f"/api/v1/conversations/{missing}/messages/stream", json=body, headers=a.h).status_code == 404
    assert a.client.get("/api/v1/conversations/not-a-uuid").status_code == 422
    cid = a.new_chat()
    for payload in ({}, {"title": "  "}, {"unknown": 1}, {"title": "t" * 201}, {"archived": "maybe"}):
        r = a.client.patch(f"/api/v1/conversations/{cid}", json=payload, headers=a.h)
        assert r.status_code == 422, payload
    for payload in ({"message": ""}, {"message": "   ", "client_request_id": str(uuid.uuid4())}, {"message": "hi"},
                    {"message": "hi", "client_request_id": "nope"}, {"message": "x" * 601, "client_request_id": str(uuid.uuid4())},
                    {"message": "hi", "client_request_id": str(uuid.uuid4()), "extra": 1}):
        r = a.client.post(f"/api/v1/conversations/{cid}/messages/stream", json=payload, headers=a.h)
        assert r.status_code == 422, payload
    assert a.client.get("/api/v1/conversations?limit=0").status_code == 422
    assert a.client.get("/api/v1/conversations?limit=101").status_code == 422


def test_validation_errors_do_not_echo_submitted_values():
    app, _, _ = make_app()
    a = Admin(app)
    secret = "super-secret-value-123"
    r = a.client.patch(f"/api/v1/conversations/{a.new_chat()}", json={"title": 5, "token": secret}, headers=a.h)
    assert r.status_code == 422 and secret not in r.text
    assert set(r.json()["error"]) >= {"code", "message", "request_id"}


# ------------------------------------------------------------------ transcripts and isolation
def test_transcript_order_pagination_and_chart_ready_responses():
    app, _, _ = make_app()
    a = Admin(app)
    cid = a.new_chat()
    for q in ("one", "two", "three"):
        a.ask(cid, q)
    page = a.client.get(f"/api/v1/conversations/{cid}/messages?limit=4").json()
    assert [m["sequence"] for m in page["items"]] == [1, 2, 3, 4] and page["next_cursor"] == 4
    rest = a.client.get(f"/api/v1/conversations/{cid}/messages?after=4&limit=4").json()
    assert [m["sequence"] for m in rest["items"]] == [5, 6] and rest["next_cursor"] is None
    assert [m["role"] for m in page["items"]] == ["user", "assistant", "user", "assistant"]
    assistant = page["items"][1]
    env = ResponseEnvelope.model_validate(assistant["response"])  # Phase 2 contract, unchanged
    assert env.charts[0].kind == "kpi" and assistant["status"] == "complete"
    assert [x["kind"] for x in assistant["artifacts"]] == ["chart", "chart", "table"]


def test_persisted_charts_replay_identically_without_rerunning_the_model():
    app, _, intel = make_app()
    a = Admin(app)
    cid = a.new_chat()
    events, _ = a.ask(cid, "avg delivery?")
    streamed = {e["data"]["id"]: e["data"]["spec"] for e in events if e["name"] == "artifact"}
    paid = len(intel.calls)
    m1 = a.client.get(f"/api/v1/conversations/{cid}/messages").json()["items"][1]
    m2 = a.client.get(f"/api/v1/conversations/{cid}/messages").json()["items"][1]
    assert m1 == m2 and len(intel.calls) == paid  # opening a saved chat never reruns the engine
    assert {x["id"]: x["spec"] for x in m1["artifacts"]} == streamed  # same ids and specs as the live stream
    assert m1["response"] == [e for e in events if e["name"] == "run.completed"][0]["data"]["response"]


def test_chats_are_isolated_from_each_other():
    app, _, intel = make_app()
    a = Admin(app)
    c1, c2 = a.new_chat(), a.new_chat()
    a.ask(c1, "question for chat one")
    a.ask(c2, "question for chat two")
    a.ask(c1, "follow-up in chat one")
    t1 = a.client.get(f"/api/v1/conversations/{c1}/messages").json()["items"]
    t2 = a.client.get(f"/api/v1/conversations/{c2}/messages").json()["items"]
    assert [m["text"] for m in t1 if m["role"] == "user"] == ["question for chat one", "follow-up in chat one"]
    assert [m["text"] for m in t2 if m["role"] == "user"] == ["question for chat two"]
    assert {m["conversation_id"] for m in t1} == {c1} and {m["conversation_id"] for m in t2} == {c2}
    threads = {q: t for q, t in intel.calls}
    assert threads["question for chat one"] == threads["follow-up in chat one"] == c1.replace("-", "")  # one LangGraph thread per chat
    assert threads["question for chat two"] == c2.replace("-", "") != threads["question for chat one"]
    # follow-up context handed to the engine is built only from the SAME chat's persisted turns
    prepared = {tid: turns for tid, turns in intel.prepared}
    assert all("chat two" not in q for q, _ in prepared[c1.replace("-", "")])


def test_follow_up_receives_previous_turns_of_the_same_chat():
    app, _, intel = make_app()
    a = Admin(app)
    cid = a.new_chat()
    a.ask(cid, "first question")
    a.ask(cid, "and what about September?")
    first, second = intel.prepared[0][1], intel.prepared[1][1]
    assert first == [] and [q for q, _ in second] == ["first question"]
    assert second[0][1]["context"]["metric"] == "average delivery time"  # verified context, no LLM replay


def test_no_data_response_is_persisted_as_a_normal_answer():
    app2, _, _ = make_app(intel=FakeIntelligence(status="no_data", answer="No matching data was found for this question."))
    a = Admin(app2)
    cid = a.new_chat()
    events, _ = a.ask(cid, "orders on the moon")
    assert events[-1]["name"] == "run.completed" and events[-1]["data"]["status"] == "no_data"
    msg = a.client.get(f"/api/v1/conversations/{cid}/messages").json()["items"][1]
    assert msg["status"] == "complete" and msg["response"]["status"] == "no_data"


def test_delete_removes_messages_runs_and_engine_thread():
    app, repo, intel = make_app()
    a = Admin(app)
    cid = a.new_chat()
    events, _ = a.ask(cid, "q")
    run_id = events[0]["data"]["run_id"]
    assert a.client.delete(f"/api/v1/conversations/{cid}?confirm=true", headers=a.h).status_code == 204
    assert a.client.get(f"/api/v1/runs/{run_id}").status_code == 404
    assert not repo.messages and not repo.runs and intel.reset == [cid.replace("-", "")]


# ------------------------------------------------------------------ cross-cutting: errors, limits, headers, health, docs
def test_error_objects_request_ids_and_security_headers():
    app, _, _ = make_app()
    c = TestClient(app)
    r = c.get("/api/v1/conversations", headers={"X-Request-ID": "client-supplied-id-1"})
    assert r.status_code == 401 and r.headers["x-request-id"] == "client-supplied-id-1"
    assert r.json()["error"]["request_id"] == "client-supplied-id-1"
    r = c.get("/api/v1/conversations", headers={"X-Request-ID": "bad id with spaces!"})
    assert r.headers["x-request-id"] != "bad id with spaces!" and len(r.headers["x-request-id"]) == 32
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    nf = c.get("/api/v1/nope")
    assert nf.status_code == 404 and nf.json()["error"]["code"] == "not_found"
    assert c.put("/api/v1/conversations", json={}).status_code in (401, 405)


def test_oversized_request_bodies_are_refused():
    app, _, _ = make_app(max_body_bytes=2048)
    a = Admin(app)
    r = a.client.post("/api/v1/conversations", json={"title": "x" * 5000}, headers=a.h)
    assert r.status_code == 413 and r.json()["error"]["code"] == "payload_too_large"


def test_message_rate_limit_returns_429_with_retry_after_and_creates_no_run():
    app, repo, intel = make_app(query_rate_per_min=2)
    a = Admin(app)
    cid = a.new_chat()
    a.ask(cid, "one")
    a.ask(cid, "two")
    r = a.client.post(f"/api/v1/conversations/{cid}/messages/stream", json={"message": "three", "client_request_id": str(uuid.uuid4())}, headers=a.h)
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1 and r.json()["error"]["code"] == "rate_limited"
    assert len(intel.calls) == 2 and len(repo.runs) == 2


def test_health_live_is_minimal_and_ready_details_are_admin_only():
    app, _, _ = make_app()
    c = TestClient(app)
    assert c.get("/health/live").json() == {"status": "ok"}
    anon = c.get("/health/ready")
    assert anon.status_code == 200 and anon.json() == {"status": "ready"}
    a = Admin(app)
    detail = a.client.get("/health/ready").json()
    assert detail["checks"]["database"] is True and detail["checks"]["intelligence"] is True


def test_ready_reports_503_when_the_engine_is_unavailable(monkeypatch):
    from backend.main import create_app
    from backend.repositories.memory import InMemoryChatRepository
    from backend.services import intelligence as svc

    def unavailable():
        raise svc.IntelligenceUnavailable("engine disabled (test)")

    monkeypatch.setattr(svc, "build_live_intelligence", unavailable)  # tests never build the live engine (no network, no credentials)
    app = create_app(make_settings(), repo=InMemoryChatRepository(), intelligence=None)
    with TestClient(app) as c:  # lifespan runs; the app still serves, readiness says degraded
        r = c.get("/health/ready")
        assert r.status_code == 503 and r.json() == {"status": "degraded"}


def test_docs_are_disabled_in_production_and_enabled_in_development():
    prod, _, _ = make_app(env="production", docs_enabled=False)
    assert TestClient(prod).get("/docs").status_code == 404 and TestClient(prod).get("/openapi.json").status_code == 404
    dev, _, _ = make_app()
    assert TestClient(dev).get("/openapi.json").status_code == 200


def test_openapi_documents_the_contract_and_reuses_phase2_schemas():
    app, _, _ = make_app()
    spec = TestClient(app).get("/openapi.json").json()
    paths = spec["paths"]
    for p, methods in {"/health/live": "get", "/health/ready": "get", "/api/v1/conversations": "get post", "/api/v1/conversations/{conversation_id}": "get patch delete",
                       "/api/v1/conversations/{conversation_id}/messages": "get", "/api/v1/conversations/{conversation_id}/messages/stream": "post",
                       "/api/v1/runs/{run_id}": "get", "/api/v1/runs/{run_id}/cancel": "post", "/api/v1/auth/login": "post",
                       "/api/v1/auth/logout": "post", "/api/v1/auth/session": "get"}.items():
        for m in methods.split():
            assert m in paths[p], (p, m)
    assert "text/event-stream" in paths["/api/v1/conversations/{conversation_id}/messages/stream"]["post"]["responses"]["200"]["content"]
    schemas = spec["components"]["schemas"]
    assert {"StreamRequest", "MessageOut", "RunOut", "RunReference", "ConversationOut", "ErrorResponse"} <= set(schemas)
    assert not any("register" in p or "signup" in p or "users" in p for p in paths)  # single admin: no sign-up / user management


def test_login_requires_username_when_configured():
    from backend.auth import AuthService, RateLimiter, hash_password

    auth = AuthService(hash_password("pw", 1000), "s" * 40, 3600, RateLimiter(5, 300), username="admin")
    assert auth.login("pw") is None
    assert auth.login("pw", "other") is None
    assert auth.login("bad", "admin") is None
    assert auth.login("pw", "admin") is not None

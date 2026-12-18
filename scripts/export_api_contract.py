"""Generate the Phase 3 handoff artifacts for the frontend team (offline: fake engine, in-memory store, NO network, NO database).

    python -m scripts.export_api_contract

Writes docs/api/openapi.json and docs/api/examples/*.json|*.txt from a real in-process run of the API, so the examples are
exactly what the server emits (the engine is the offline test double, so the answer text is illustrative).
"""
import json
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from tests.backend_helpers import ORIGIN, PASSWORD, Admin, FakeIntelligence, make_app

OUT = Path(__file__).resolve().parent.parent / "docs" / "api"


def _dump(name: str, obj) -> None:
    path = OUT / "examples" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(obj if isinstance(obj, str) else json.dumps(obj, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")


def main() -> None:
    app, repo, intel = make_app(intel=FakeIntelligence())
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "openapi.json").write_text(json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    anon = TestClient(app)
    _dump("auth_login_request.json", {"password": "<admin password>"})
    r = anon.post("/api/v1/auth/login", json={"password": PASSWORD}, headers={"Origin": ORIGIN})
    _dump("auth_login_response.json", {**r.json(), "csrf_token": "<csrf token>"})
    _dump("error_unauthenticated.json", anon.get("/api/v1/conversations").json())

    a = Admin(app)
    cid = a.new_chat()
    _dump("conversation_created.json", a.client.get(f"/api/v1/conversations/{cid}").json())
    key = str(uuid.uuid4())
    _dump("stream_request.json", {"message": "What was the average delivery time in October 2024?", "client_request_id": key})
    body = {"message": "What was the average delivery time in October 2024?", "client_request_id": key}
    with a.client.stream("POST", f"/api/v1/conversations/{cid}/messages/stream", json=body, headers=a.h) as resp:
        raw = "".join(resp.iter_text())
    _dump("sse_stream_sample.txt", raw)
    _dump("sse_stream_events.json", [{"event": b.split("\n")[0][7:], "frame": b} for b in raw.split("\n\n") if b])
    ref = a.client.post(f"/api/v1/conversations/{cid}/messages/stream", json=body, headers=a.h)
    _dump("stream_replay_reference_response.json", ref.json())
    run_id = ref.json()["run_id"]
    _dump("run_status_response.json", a.client.get(f"/api/v1/runs/{run_id}").json())
    _dump("sidebar_list_response.json", a.client.get("/api/v1/conversations").json())
    _dump("messages_response.json", a.client.get(f"/api/v1/conversations/{cid}/messages").json())
    _dump("error_validation.json", a.client.patch(f"/api/v1/conversations/{cid}", json={}, headers=a.h).json())
    _dump("error_conflict_run_in_progress.json", {"error": {"code": "run_in_progress", "message": "This request is already running.",
                                                           "request_id": "<request id>", "details": {"run_id": run_id}}})
    print("wrote", OUT / "openapi.json", "and", len(list((OUT / "examples").iterdir())), "examples")


if __name__ == "__main__":
    main()

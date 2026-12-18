from tests.backend_helpers import Admin, make_app


def test_smoke_full_round_trip():
    app, repo, intel = make_app()
    a = Admin(app)
    cid = a.new_chat()
    events, raw = a.ask(cid, "What was the average delivery time in October 2024?")
    names = [e["name"] for e in events]
    assert names[0] == "run.started" and names[-1] == "run.completed", names
    r = a.client.get(f"/api/v1/conversations/{cid}/messages")
    assert r.status_code == 200 and [m["role"] for m in r.json()["items"]] == ["user", "assistant"]

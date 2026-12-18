"""Shared test doubles for the backend: a controllable fake intelligence engine and a signed-in TestClient factory."""
from __future__ import annotations

import json
import threading
import time

from fastapi.testclient import TestClient

from backend.auth import hash_password
from backend.config import Settings
from backend.main import create_app
from backend.repositories.memory import InMemoryChatRepository
from intelligence.schemas import (Axis, ChartSpec, Evidence, Intent, Metric, QuestionContext, ResponseEnvelope, Series, TableData,
                                  UsageInfo)

PASSWORD = "correct horse battery staple"
ORIGIN = "http://localhost:3000"


def make_envelope(question: str, thread_id: str, status: str = "ok", answer: str | None = None) -> ResponseEnvelope:
    return ResponseEnvelope(
        status=status, answer=answer if answer is not None else f"Average delivery time was 20.09 minutes. (asked: {question[:40]})",
        metrics=[Metric(name="avg_delivery_minutes", value=20.09, unit="minutes")],
        tables=[TableData(title="avg", columns=["avg_delivery_minutes", "orders"], rows=[[20.09, 247]], total_rows=1)],
        charts=[ChartSpec(kind="kpi", title="avg", unit="minutes", labels=["avg_delivery_minutes"], series=[Series(name="avg_delivery_minutes", values=[20.09])]),
                ChartSpec(kind="bar", title="by day", x=Axis(label="day", type="category"), y=Axis(label="minutes", type="numeric"),
                          labels=["Mon", "Tue"], series=[Series(name="minutes", values=[19.0, 21.0])])],
        evidence=[Evidence(kind="sql", id="sql:avg_delivery_time", summary="1 row(s) from v_ai_orders")],
        warnings=["Denominator: orders in the period with a delivery time."],
        context=QuestionContext(session_id=thread_id, intent=Intent.sql, metric="average delivery time", filters={"area": "Downtown"}, date_range="2024-10-01..2024-11-01"),
        follow_ups=["How does this compare with September 2024?"], usage=UsageInfo(llm_calls=3, input_tokens=100, output_tokens=40))


class FakeIntelligence:
    """Implements the IntelligenceService interface. `gate` (Event) holds the run before its final event; `fail` raises mid-run."""

    def __init__(self, delay: float = 0.0, gate: threading.Event | None = None, fail: bool = False, status: str = "ok", answer: str | None = None):
        self.delay, self.gate, self.fail, self.status, self.answer = delay, gate, fail, status, answer
        self.calls: list = []       # (question, thread_id): one entry per paid run
        self.memory: dict = {}      # thread_id -> last question (isolation checks)
        self.prepared: list = []    # (thread_id, turns)
        self.reset: list = []
        self.started = threading.Event()
        self.nodes = ("router", "plan_sql", "analytics", "compose", "finalize")

    def stream(self, question, thread_id):
        self.calls.append((question, thread_id))
        self.started.set()
        self.memory[thread_id] = question
        for n in self.nodes:
            if self.delay:
                time.sleep(self.delay)
            if self.fail and n == "analytics":
                raise RuntimeError("boom with secret postgres://u:p@h/db")
            yield {"type": "node", "node": n, "info": "x", "calls": 1, "status": None, "intent": "sql" if n == "router" else None}
            if self.gate is not None and n == "plan_sql":
                self.gate.wait(timeout=10)
        yield {"type": "final", "envelope": make_envelope(question, thread_id, self.status, self.answer)}

    def prepare_thread(self, thread_id, turns):
        self.prepared.append((thread_id, list(turns)))

    def reset_thread(self, thread_id):
        self.reset.append(thread_id)

    def ready(self):
        return True


def make_settings(**kw) -> Settings:
    base = dict(store="memory", admin_password_hash=hash_password(PASSWORD, 1000), session_secret="s" * 40, cookie_secure=False,
                cors_origins=(ORIGIN,), sse_keepalive_s=0.2, heartbeat_s=0.2, query_rate_per_min=1000, stale_run_s=60)
    base.update(kw)
    return Settings(**base)


def make_app(intel=None, repo=None, **settings_kw):
    repo = repo if repo is not None else InMemoryChatRepository()
    intel = intel if intel is not None else FakeIntelligence()
    app = create_app(make_settings(**settings_kw), repo=repo, intelligence=intel)
    return app, repo, intel


class Admin:
    """TestClient already signed in; `h` holds the CSRF + Origin headers every browser mutation would carry."""

    def __init__(self, app):
        self.client = TestClient(app, base_url="http://testserver")
        r = self.client.post("/api/v1/auth/login", json={"password": PASSWORD}, headers={"Origin": ORIGIN})
        assert r.status_code == 200, r.text
        self.csrf = r.json()["csrf_token"]
        self.h = {"X-CSRF-Token": self.csrf, "Origin": ORIGIN}

    def new_chat(self, title=None) -> str:
        r = self.client.post("/api/v1/conversations", json={"title": title} if title else {}, headers=self.h)
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def ask(self, conv_id: str, message: str, key: str | None = None) -> tuple:
        """POST the stream request and return (events, raw_text). Each event: dict from the JSON data frame."""
        import uuid

        body = {"message": message, "client_request_id": key or str(uuid.uuid4())}
        with self.client.stream("POST", f"/api/v1/conversations/{conv_id}/messages/stream", json=body, headers=self.h) as r:
            assert r.status_code == 200, r.read()
            raw = "".join(r.iter_text())
        return parse_sse(raw), raw


def parse_sse(raw: str) -> list:
    events = []
    for block in raw.split("\n\n"):
        block = block.strip("\n")
        if not block or block.startswith(":"):
            continue
        name = next(l[7:] for l in block.split("\n") if l.startswith("event: "))
        data = next(l[6:] for l in block.split("\n") if l.startswith("data: "))
        events.append({"name": name, **json.loads(data)})
    return events

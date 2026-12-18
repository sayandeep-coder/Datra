"""Chat runs: durable, idempotent, cancellable AI runs streamed as Server-Sent Events.

Lifecycle (never holds a database transaction open across the LLM):
  1. begin(): ONE atomic transaction stores the user message, an assistant placeholder (pending) and the run row
     (idempotency key + one-active-run-per-conversation enforced in PostgreSQL).
  2. A worker thread runs the Phase 2 graph; the async generator only forwards events to the client.
  3. The verified envelope + run state are committed atomically (finish_run) BEFORE answer text / artifacts / the terminal
     event are emitted, so "run.completed" always means "durable".
  4. Cancel (explicit or client disconnect) stops the graph at the next node boundary (an in-flight provider HTTP call cannot
     be interrupted) and persists `cancelled`; partial output is never labelled complete.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from backend.config import Settings
from backend.repositories.base import RepositoryError, StartResult, derive_title
from backend.schemas.errors import ApiError
from backend.services import sse
from backend.services.intelligence import IntelligenceService, thread_id_for
from intelligence.guard import scrub_output

log = logging.getLogger("datra.backend")

STAGE_LABEL = {"planning": "Understanding your question", "querying_data": "Querying data", "analysing": "Analysing results",
               "retrieving_context": "Retrieving context", "verifying": "Verifying the answer"}
_SAFE_CODE = re.compile(r"[^a-z0-9_:\[\]]")


class RunHandle:
    def __init__(self):
        self.cancel = threading.Event()
        self.terminal = threading.Event()  # a terminal event has been (or is being) emitted
        self.done = threading.Event()      # worker fully finished (persistence complete)


class RunRegistry:
    def __init__(self):
        self._h: dict = {}
        self._lock = threading.Lock()

    def add(self, run_id: str) -> RunHandle:
        with self._lock:
            self._h[run_id] = RunHandle()
            return self._h[run_id]

    def get(self, run_id: str) -> Optional[RunHandle]:
        with self._lock:
            return self._h.get(run_id)

    def remove(self, run_id: str) -> None:
        with self._lock:
            self._h.pop(run_id, None)

    def count(self) -> int:
        with self._lock:
            return len(self._h)


class _Heartbeat:
    def __init__(self, repo, run_id: str, interval: float):
        self.repo, self.run_id, self.interval, self._stop = repo, run_id, interval, threading.Event()
        self._t = threading.Thread(target=self._loop, daemon=True, name="datra-heartbeat")

    def _loop(self):
        while not self._stop.wait(self.interval):
            try:
                self.repo.heartbeat(self.run_id)
            except Exception:
                pass

    def start(self):
        self._t.start()

    def stop(self):
        self._stop.set()


def _next_stage(node: str, upd: dict, intent: Optional[str]) -> Optional[str]:
    status = upd.get("status")
    if node == "router":
        if status in ("unsupported", "clarification", "error"):
            return None
        return "retrieving_context" if upd.get("intent") == "rag" else "querying_data"
    if node == "plan_sql":
        return None if status in ("clarification", "error") else "analysing"
    if node == "analytics":
        return "retrieving_context" if intent == "hybrid" else "verifying"
    if node == "retrieve_docs":
        return "verifying"
    return None


def _error_code(envelope) -> str:
    for w in envelope.warnings:
        if w.startswith(("llm:", "sql_error:", "graph_error")):
            return _SAFE_CODE.sub("", w.lower())[:60] or "agent_error"
    return "agent_error"


class ChatService:
    def __init__(self, repo, intelligence: IntelligenceService, settings: Settings):
        self.repo, self.intelligence, self.settings = repo, intelligence, settings
        self.registry = RunRegistry()
        self._pool = ThreadPoolExecutor(max_workers=settings.max_concurrent_runs, thread_name_prefix="datra-run")

    # ------------------------------------------------------------ start
    def recover(self) -> int:
        """Startup: single-process deployment, so any run still 'running' belongs to a dead process -> interrupted."""
        return self.repo.interrupt_stale(0)

    def begin(self, conversation_id: str, message: str, key: str) -> tuple:
        if self.registry.count() >= self.settings.max_concurrent_runs:
            raise ApiError(429, "too_many_runs", "The server is busy with other AI requests. Please retry shortly.", headers={"Retry-After": "5"})
        text = scrub_output(message)  # contact data / secrets never reach storage or the model
        res = self.repo.start_run(conversation_id, text, key, hashlib.sha256(text.encode()).hexdigest(), derive_title(text), self.settings.stale_run_s)
        return res, text

    # ------------------------------------------------------------ streaming
    async def stream(self, run: dict, question: str, request=None):
        """Async generator of SSE byte frames for a freshly created run. Cancels the run if the client goes away."""
        loop = asyncio.get_running_loop()
        q: asyncio.Queue = asyncio.Queue()
        handle = self.registry.add(run["id"])
        closed = False

        def emit(name: str, data: dict) -> None:
            if closed:
                return
            try:
                loop.call_soon_threadsafe(q.put_nowait, (name, data))
            except RuntimeError:  # loop already closed (server shutting down)
                pass

        seq = 0
        try:
            started = {"run_id": run["id"], "conversation_id": run["conversation_id"], "user_message_id": run["user_message_id"],
                       "assistant_message_id": run["assistant_message_id"]}
            self._pool.submit(self._execute, run, question, handle, emit)  # the worker owns the run lifecycle from here on,
            seq += 1                                                         # even if the client vanishes right after run.started
            yield sse.frame("run.started", seq, run["id"], started)
            while True:
                try:
                    name, data = await asyncio.wait_for(q.get(), self.settings.sse_keepalive_s)
                except asyncio.TimeoutError:
                    yield sse.HEARTBEAT
                    if request is not None and await request.is_disconnected():
                        return
                    continue
                seq += 1
                yield sse.frame(name, seq, run["id"], data)
                if name in sse.TERMINAL_EVENTS:
                    return
        finally:
            closed = True
            if not handle.terminal.is_set():  # client left (or the task was cancelled) before a terminal event: cancel the run
                handle.cancel.set()

    # ------------------------------------------------------------ worker
    def _execute(self, run: dict, question: str, handle: RunHandle, emit) -> None:
        run_id = run["id"]
        hb = _Heartbeat(self.repo, run_id, self.settings.heartbeat_s)
        hb.start()

        def terminal(name: str, data: dict) -> None:
            handle.terminal.set()
            emit(name, data)

        try:
            self._run_graph(run, question, handle, emit, terminal)
        except Exception as exc:
            log.error("run %s failed: %s", run_id, type(exc).__name__)  # class name only: never messages, SQL or payloads
            code = "persistence_unavailable" if isinstance(exc, RepositoryError) else "internal_error"
            try:
                self.repo.finish_run(run_id, "failed", "I couldn't complete that request.", None, "failed", code, None)
            except Exception:
                pass
            if not handle.terminal.is_set():
                terminal("run.error", {"run_id": run_id, "code": code, "message": "The request could not be completed.", "retryable": True,
                                       "message_id": run["assistant_message_id"]})
        finally:
            hb.stop()
            self.registry.remove(run_id)
            handle.done.set()

    def _cancelled(self, handle: RunHandle, run_id: str) -> bool:
        return handle.cancel.is_set() or self.repo.cancel_requested(run_id)

    def _run_graph(self, run: dict, question: str, handle: RunHandle, emit, terminal) -> None:
        run_id, conv_id, am_id = run["id"], run["conversation_id"], run["assistant_message_id"]
        tid = thread_id_for(conv_id)
        self.intelligence.prepare_thread(tid, self.repo.recent_turns(conv_id, 4))

        def progress(stage: str, state: str) -> None:
            emit("progress", {"stage": stage, "label": STAGE_LABEL[stage], "state": state})

        progress("planning", "started")
        envelope, intent, cancelled = None, None, False
        t_start = last = time.perf_counter()
        stage_ms: dict = {}
        gen = self.intelligence.stream(question, tid)
        try:
            for ev in gen:
                if self._cancelled(handle, run_id):
                    cancelled = True
                    break
                if ev["type"] == "node":
                    node = ev["node"]
                    now = time.perf_counter()
                    stage_ms[node] = int((now - last) * 1000)  # time spent in this graph node (timing only, no content)
                    last = now
                    stage = sse.NODE_STAGE.get(node)
                    if node == "router":
                        intent = ev.get("intent")
                    if stage:
                        progress(stage, "done")
                    nxt = _next_stage(node, {"status": ev.get("status"), "intent": ev.get("intent")}, intent)
                    if nxt:
                        progress(nxt, "started")
                elif ev["type"] == "final":
                    envelope = ev["envelope"]
        finally:
            close = getattr(gen, "close", None)
            if close:
                close()
        if not cancelled and self._cancelled(handle, run_id):
            cancelled = True
        usage = getattr(envelope, "usage", None)
        log.info("run timing: total_ms=%d node_ms=%s llm_calls=%s llm_ms=%s", int((time.perf_counter() - t_start) * 1000), stage_ms,
                 getattr(usage, "llm_calls", None), getattr(usage, "latency_ms", None))

        if cancelled:
            self.repo.finish_run(run_id, "cancelled", "", None, "cancelled", "cancelled", None)
            terminal("run.cancelled", {"run_id": run_id, "message_id": am_id, "status": "cancelled"})
            return
        if envelope is None:
            raise RuntimeError("no_final_envelope")

        resp = envelope.model_dump(mode="json")
        failed = envelope.status == "error"
        code = _error_code(envelope) if failed else None
        committed = self.repo.finish_run(run_id, "failed" if failed else "completed", envelope.answer, resp,
                                         "failed" if failed else "complete", code, resp.get("usage"))
        if not committed:  # cancelled / interrupted by someone else while we were finishing: that state wins
            cur = self.repo.get_run(run_id) or {}
            if cur.get("status") == "cancelled":
                terminal("run.cancelled", {"run_id": run_id, "message_id": am_id, "status": "cancelled"})
            else:
                terminal("run.error", {"run_id": run_id, "code": cur.get("error_code") or "interrupted", "message": "The run was interrupted.",
                                       "retryable": True, "message_id": am_id})
            return

        # durable now: stream the VERIFIED answer text (word-group fragments, not provider tokens) and each artifact once
        for chunk in sse.answer_chunks(envelope.answer):
            emit("answer.delta", {"run_id": run_id, "message_id": am_id, "text": chunk, "source": "verified_answer"})
        for art in sse.build_artifacts(am_id, resp):
            emit("artifact", {"run_id": run_id, "message_id": am_id, **art})
        conv = self.repo.get_conversation(conv_id) or {}
        sidebar = {k: conv.get(k) for k in ("id", "title", "last_message_at", "updated_at")}
        if failed:
            terminal("run.error", {"run_id": run_id, "code": code, "message": envelope.answer, "retryable": True, "message_id": am_id,
                                   "conversation": sidebar})
        else:
            terminal("run.completed", {"run_id": run_id, "conversation_id": conv_id, "message_id": am_id, "status": envelope.status,
                                       "response": resp, "conversation": sidebar})

    # ------------------------------------------------------------ run status / cancel
    def get_run(self, run_id: str) -> Optional[dict]:
        run = self.repo.get_run(run_id)
        if run and run["status"] == "running" and self.registry.get(run_id) is None:
            self.repo.interrupt_stale(self.settings.stale_run_s)  # orphaned by a crash/restart: mark interrupted once safely stale
            run = self.repo.get_run(run_id)
        return run

    def cancel(self, run_id: str) -> Optional[dict]:
        run = self.repo.get_run(run_id)
        if not run or run["status"] != "running":
            return run
        handle = self.registry.get(run_id)
        self.repo.request_cancel(run_id)
        if handle is None:  # orphan: its process is gone, nobody will ever finish it
            self.repo.finish_run(run_id, "cancelled", "", None, "cancelled", "cancelled", None)
        else:
            handle.cancel.set()
            handle.done.wait(timeout=2.0)
        return self.repo.get_run(run_id)

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

"""Server-Sent Events framing and message/artifact projection shared by streaming and history (identical replay)."""
from __future__ import annotations

import json
import re

TERMINAL_EVENTS = frozenset({"run.completed", "run.error", "run.cancelled"})
SSE_HEADERS = {"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"}

# stage labels exposed to the client (no internal node names, no model reasoning)
NODE_STAGE = {"router": "planning", "plan_sql": "querying_data", "analytics": "analysing", "retrieve_docs": "retrieving_context",
              "compose": "verifying"}


def frame(name: str, seq: int, run_id: str, data: dict) -> bytes:
    """One SSE frame. JSON is single-line (newlines escaped), UTF-8, terminated by a blank line."""
    payload = json.dumps({"seq": seq, "event": name, "run_id": run_id, "data": data}, ensure_ascii=False, default=str, separators=(",", ":"))
    return f"event: {name}\nid: {seq}\ndata: {payload}\n\n".encode("utf-8")


HEARTBEAT = b": heartbeat\n\n"


def answer_chunks(text: str, size: int = 48) -> list:
    """Split VERIFIED text into whole-word fragments (their concatenation equals the text exactly)."""
    out, cur = [], ""
    for tok in re.findall(r"\S+\s*|\s+", text):
        if cur and len(cur) + len(tok) > size:
            out.append(cur)
            cur = ""
        cur += tok
    if cur:
        out.append(cur)
    return out


def build_artifacts(message_id: str, response: dict | None) -> list:
    """Stable artifact ids derived from the persisted message, so a reload yields exactly what the stream emitted."""
    if not response:
        return []
    arts = []
    for i, ch in enumerate(response.get("charts") or []):
        arts.append({"id": f"{message_id}:chart:{i}", "kind": "chart", "spec": ch})
    for i, tb in enumerate(response.get("tables") or []):
        arts.append({"id": f"{message_id}:table:{i}", "kind": "table", "spec": tb})
    return arts


def message_view(m: dict) -> dict:
    return {**m, "artifacts": build_artifacts(m["id"], m.get("response")) if m["role"] == "assistant" else []}

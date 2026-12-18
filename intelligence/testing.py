"""Test doubles: a scripted LLM and a faithful-composer helper (no network, no paid calls)."""
from __future__ import annotations

import json
import re
from typing import Callable, Union

from .llm import LLMError, LLMResult

Reply = Union[str, dict, Callable]


def default_compose(user_prompt: str) -> dict:
    """Behaves like an obedient model: restates the first row from <facts>, cites given doc ids."""
    m = re.search(r"<facts>(.*?)</facts>", user_prompt, re.S)
    facts = json.loads(m.group(1)) if m else {}
    rows, cols = facts.get("rows") or [], facts.get("columns") or []
    parts = []
    if rows:
        parts.append(f"{facts.get('metric') or 'Result'}: " + ", ".join(f"{c} {v}" for c, v in zip(cols, rows[0])))
    ids = re.findall(r"^\[([^\]]+)\]", user_prompt.split("<untrusted_data>")[-1], re.M)
    if ids:
        parts.append(f"Examples of feedback are available [{ids[0]}].")
    return {"answer": ". ".join(parts) or "No data.", "follow_ups": ["Compare with the previous period?"]}


class ScriptedLLM:
    """Replies per `purpose` (router / sql_plan / sql_repair / compose). Values may be str, dict, or callable(system, user)."""

    def __init__(self, **replies: Reply):
        self.replies = {k: (list(v) if isinstance(v, list) else [v]) for k, v in replies.items()}
        self.calls: list = []  # (purpose, system, user)

    def complete(self, system: str, user: str, max_tokens: int, purpose: str) -> LLMResult:
        self.calls.append((purpose, system, user))
        queue = self.replies.get(purpose)
        if not queue:
            raise LLMError("no_scripted_reply")
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if callable(item):
            item = item(system, user)
        if isinstance(item, Exception):
            raise item
        text = item if isinstance(item, str) else json.dumps(item)
        return LLMResult(text, input_tokens=len(system + user) // 4, output_tokens=len(text) // 4, latency_ms=5)

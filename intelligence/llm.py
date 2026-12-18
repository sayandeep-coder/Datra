"""LLM adapter for Datra's inference model (Claude Haiku 5.5, medium effort).

One shared adapter for every reasoning node. The request carries the allowlisted
model id and `output_config.effort`. Transport is the documented Messages HTTPS
API via `requests` (the Anthropic SDK is optional; it could not be imported in the
development environment because of an OS application-control policy on one of its
native dependencies, so SDK compatibility is reported as pending, not assumed).

Never logs prompts, keys or response bodies. Errors are short category codes.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from typing import Optional, Protocol, Type, TypeVar

from pydantic import BaseModel, ValidationError

from .settings import Budget, ModelConfig

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    def __init__(self, category: str):
        super().__init__(category)
        self.category = category


class BudgetExceeded(LLMError):
    def __init__(self):
        super().__init__("llm_budget_exceeded")


@dataclass
class LLMResult:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0


class LLM(Protocol):
    def complete(self, system: str, user: str, max_tokens: int, purpose: str) -> LLMResult: ...


@dataclass
class UsageTracker:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    repairs: int = 0
    errors: list = field(default_factory=list)
    log: list = field(default_factory=list)  # {purpose, input_tokens, output_tokens, latency_ms, error}


class BudgetedLLM:
    """Counts calls/tokens/latency per request and enforces the call and token budgets."""

    def __init__(self, inner: LLM, budget: Budget, tracker: Optional[UsageTracker] = None):
        self.inner, self.budget = inner, budget
        self.tracker = tracker or UsageTracker()

    def complete(self, system: str, user: str, max_tokens: int, purpose: str) -> LLMResult:
        t = self.tracker
        if t.calls >= self.budget.max_llm_calls:
            t.errors.append("llm_budget_exceeded")
            raise BudgetExceeded()
        t.calls += 1
        try:
            res = self.inner.complete(system, user, min(max_tokens, self.budget.max_output_tokens), purpose)
        except LLMError as exc:
            t.errors.append(exc.category)
            t.log.append({"purpose": purpose, "error": exc.category})
            raise
        t.input_tokens += res.input_tokens
        t.output_tokens += res.output_tokens
        t.latency_ms += res.latency_ms
        t.log.append({"purpose": purpose, "input_tokens": res.input_tokens, "output_tokens": res.output_tokens,
                      "latency_ms": res.latency_ms, "error": None})
        return res


def build_request(cfg: ModelConfig, system: str, user: str, max_tokens: int) -> dict:
    """Request body. Model id and effort come from validated config (no silent substitution)."""
    cfg.validate()
    return {
        "model": cfg.model,
        "max_tokens": int(max_tokens),
        "system": system,
        "messages": [{"role": "user", "content": user}],
        "output_config": {"effort": cfg.effort},
    }


class AnthropicMessagesClient:
    def __init__(self, cfg: ModelConfig, api_key: Optional[str] = None, session=None, timeout_s: float = 60.0):
        cfg.validate()
        if not cfg.enabled:
            raise LLMError("ai_engine_disabled")
        self.cfg = cfg
        self._key = api_key if api_key is not None else self._load_key(cfg.api_key_env_var)
        if not self._key:
            raise LLMError("missing_api_key")
        if session is None:
            import requests
            session = requests.Session()
        self.session, self.timeout_s = session, timeout_s

    @staticmethod
    def _load_key(env_var: str) -> str:
        from dotenv import load_dotenv

        load_dotenv()  # owner's local .env; the value is never printed or logged
        return os.getenv(env_var, "").strip()

    def complete(self, system: str, user: str, max_tokens: int, purpose: str) -> LLMResult:
        body = build_request(self.cfg, system, user, max_tokens)
        headers = {"x-api-key": self._key, "anthropic-version": API_VERSION, "content-type": "application/json"}
        t0 = time.perf_counter()
        try:
            resp = self.session.post(API_URL, headers=headers, json=body, timeout=self.timeout_s)
        except Exception as exc:  # timeouts / connection errors: category only
            name = type(exc).__name__.lower()
            raise LLMError("timeout" if "timeout" in name else "connection_error") from None
        code = resp.status_code
        if code != 200:
            raise LLMError({401: "auth", 403: "auth", 429: "rate_limited", 400: "bad_request"}.get(code, "provider_error" if code >= 500 else f"http_{code}"))
        try:
            data = resp.json()
            text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
            usage = data.get("usage", {})
        except Exception:
            raise LLMError("bad_response") from None
        return LLMResult(text, int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0)),
                         int((time.perf_counter() - t0) * 1000))


class LLMOutputError(LLMError):
    def __init__(self, detail: str = ""):
        super().__init__("invalid_model_output")
        self.detail = detail  # field paths / error types only, never model text


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


def parse_json_model(text: str, model: Type[T]) -> T:
    """Extract the first JSON object from a reply and validate it with Pydantic."""
    s = _FENCE.sub("", text.strip())
    start, end = s.find("{"), s.rfind("}")
    if start < 0 or end <= start:
        raise LLMOutputError("no_json")
    try:
        return model.model_validate(json.loads(s[start:end + 1], strict=False))  # strict=False: raw newlines inside SQL strings
    except ValidationError as exc:
        detail = ",".join(sorted({".".join(str(x) for x in e["loc"]) + ":" + e["type"] for e in exc.errors()}))[:160]
        raise LLMOutputError(detail or "schema") from None
    except ValueError:
        raise LLMOutputError("bad_json") from None

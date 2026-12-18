"""Internal allowlisted tool registry for the Datra agent. No MCP, no HTTP discovery.

Six curated Python tools wrap the Phase 2 implementations (catalog, retriever, SQL validator + read-only
executor, analytics, verification). The LangGraph nodes reach them ONLY through `ToolRegistry.call`, which:
  * enforces the allowlist at execution time (an unknown name is refused, whoever asked),
  * validates every argument with a strict typed model (unknown fields are rejected),
  * applies a per-tool timeout and a result-size cap,
  * maps unexpected failures to a sanitized `ToolError` (no raw messages, SQL parameters or stack traces),
  * lets the declared, already-sanitized SQL error types (SQLRejected / QueryError) through so the graph can repair.
Tools have no access to chat deletion, login, credentials, the filesystem, arbitrary HTTP or unrestricted SQL.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import dataclass
from typing import Any, Callable, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .analytics_tools import build_outputs
from .catalog import relevant_views, render_schema
from .guard import scrub_output
from .settings import Budget
from .sql_executor import QueryError, QueryResult, execute_checked
from .sql_validator import SQLRejected
from .templates import TEMPLATE_BY_ID, bind_params, describe_templates
from .verification import verify_answer

PASS_THROUGH = (SQLRejected, QueryError)  # declared, sanitized error contract of execute_sql
_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="datra-tool")


class ToolError(RuntimeError):
    """Sanitized tool failure. `code` is a short machine code; the message never contains user data or SQL."""

    def __init__(self, code: str, retryable: bool = False):
        super().__init__(code)
        self.code, self.retryable = code, retryable


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- typed inputs
class DiscoverSchemaIn(_Args):
    question: str = Field(max_length=600)
    metric: Optional[str] = Field(default=None, max_length=200)


class RetrieveDocumentsIn(_Args):
    query: str = Field(min_length=1, max_length=500)
    filters: dict[str, str] = Field(default_factory=dict, max_length=4)
    top_k: int = Field(default=6, ge=1, le=10)


class ExecuteSqlIn(_Args):
    template_id: Optional[str] = Field(default=None, max_length=80)
    sql: Optional[str] = Field(default=None, max_length=4000)
    params: dict[str, Any] = Field(default_factory=dict, max_length=24)


class ResultSet(_Args):
    columns: list[str] = Field(max_length=60)
    rows: list[list[Any]] = Field(max_length=500)
    truncated: bool = False
    elapsed_ms: int = 0


class AnalyzeDataIn(_Args):
    result: ResultSet
    template_id: Optional[str] = Field(default=None, max_length=80)
    title: str = Field(default="Result", max_length=200)
    max_rows: int = Field(default=200, ge=1, le=500)


class GenerateChartIn(_Args):
    result: ResultSet
    template_id: Optional[str] = Field(default=None, max_length=80)
    title: str = Field(default="Result", max_length=200)


class VerifyResultsIn(_Args):
    answer: str = Field(max_length=4000)
    fact_values: list[float] = Field(default_factory=list, max_length=5000)
    allowed_citations: list[str] = Field(default_factory=list, max_length=100)
    allow_numbers: list[float] = Field(default_factory=list, max_length=500)
    has_rows: bool = True
    associational: bool = True


# ---------------------------------------------------------------- implementations
@dataclass
class ToolContext:
    runner: Any
    retriever: Any = None
    budget: Budget = None

    def __post_init__(self):
        self.budget = self.budget or Budget()


def _qr(r: ResultSet) -> QueryResult:
    return QueryResult(list(r.columns), [tuple(x) for x in r.rows], r.truncated, r.elapsed_ms)


def _discover_schema(ctx: ToolContext, a: DiscoverSchemaIn) -> dict:
    return {"schema": render_schema(relevant_views(a.question, a.metric)), "templates": describe_templates()}


def _retrieve_documents(ctx: ToolContext, a: RetrieveDocumentsIn) -> dict:
    if ctx.retriever is None:
        raise ToolError("unavailable")
    chunks = ctx.retriever.search(a.query, min(a.top_k, ctx.budget.retrieval_top_k), a.filters or None)
    # secret-shaped strings never reach the model or the caller
    return {"chunks": [{**c, "text": scrub_output(c["text"])} for c in chunks]}


def _execute_sql(ctx: ToolContext, a: ExecuteSqlIn) -> dict:
    if a.template_id:
        tpl = TEMPLATE_BY_ID.get(a.template_id)
        if tpl is None:
            raise SQLRejected("unknown_template")
        try:
            params = bind_params(tpl, a.params)
        except ValueError as exc:
            raise SQLRejected(str(exc)) from None
        res = execute_checked(ctx.runner, tpl.sql, params, ctx.budget)
    else:
        res = execute_checked(ctx.runner, a.sql or "", a.params, ctx.budget)
    return {"columns": list(res.columns), "rows": [list(r) for r in res.rows], "truncated": res.truncated,
            "elapsed_ms": res.elapsed_ms, "sql": res.sql, "views": list(res.views)}


def _analyze_data(ctx: ToolContext, a: AnalyzeDataIn) -> dict:
    metrics, tables, _charts, facts = build_outputs(_qr(a.result), TEMPLATE_BY_ID.get(a.template_id or ""), a.title, a.max_rows)
    return {"metrics": [m.model_dump(mode="json") for m in metrics], "tables": [t.model_dump(mode="json") for t in tables], "facts": facts}


def _generate_chart(ctx: ToolContext, a: GenerateChartIn) -> dict:
    _m, _t, charts, _f = build_outputs(_qr(a.result), TEMPLATE_BY_ID.get(a.template_id or ""), a.title, ctx.budget.max_rows)
    return {"charts": [c.model_dump(mode="json") for c in charts]}


def _verify_results(ctx: ToolContext, a: VerifyResultsIn) -> dict:
    v = verify_answer(a.answer, a.fact_values, set(a.allowed_citations), allow_numbers=set(a.allow_numbers), needs_data=True,
                      has_rows=a.has_rows, associational=a.associational)
    return {"ok": v.ok, "problems": list(v.problems)}


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type
    fn: Callable
    timeout_s: Optional[float]
    max_result_bytes: int


SPECS = (
    ToolSpec("discover_schema", "Return sanitized view/column metadata, metric definitions and approved query templates for a question.",
             DiscoverSchemaIn, _discover_schema, None, 60_000),
    ToolSpec("retrieve_documents", "Search approved pgvector chunks (knowledge docs and redacted feedback); returns bounded cited excerpts.",
             RetrieveDocumentsIn, _retrieve_documents, 15.0, 120_000),
    ToolSpec("execute_sql", "Run an approved template or a validated read-only SELECT over the v_ai_* views (timeouts, cost and row caps).",
             ExecuteSqlIn, _execute_sql, 20.0, 400_000),
    ToolSpec("analyze_data", "Deterministic metrics, table and citable facts from an authorized result set.",
             AnalyzeDataIn, _analyze_data, 5.0, 400_000),
    ToolSpec("generate_chart", "Typed chart/KPI specifications built from verified result data.",
             GenerateChartIn, _generate_chart, 5.0, 400_000),
    ToolSpec("verify_results", "Reconcile numbers, citations and causal wording of a drafted answer against tool facts.",
             VerifyResultsIn, _verify_results, 5.0, 10_000),
)
ALLOWED_TOOLS = frozenset(s.name for s in SPECS)


class ToolRegistry:
    def __init__(self, ctx: ToolContext, specs: tuple = SPECS):
        self.ctx = ctx
        self._tools = {s.name: s for s in specs}

    @property
    def names(self) -> frozenset:
        return frozenset(self._tools)

    def describe(self) -> list:
        """Sanitized listing (names, descriptions, input schemas) for documentation/admin use. Never includes payloads."""
        return [{"name": s.name, "description": s.description, "input_schema": s.input_model.model_json_schema(),
                 "timeout_s": s.timeout_s, "max_result_bytes": s.max_result_bytes} for s in self._tools.values()]

    def call(self, name: str, args: dict | None = None) -> dict:
        spec = self._tools.get(name)
        if spec is None or name not in ALLOWED_TOOLS:
            raise ToolError("tool_not_allowed")
        try:
            parsed = spec.input_model.model_validate(args or {})
        except ValidationError as exc:  # field paths + error types only, never values
            raise ToolError("invalid_arguments:" + ",".join(".".join(map(str, e["loc"])) for e in exc.errors()[:5])) from None
        try:
            if spec.timeout_s:
                fut = _POOL.submit(spec.fn, self.ctx, parsed)
                out = fut.result(timeout=spec.timeout_s)
            else:
                out = spec.fn(self.ctx, parsed)
        except FutureTimeout:
            raise ToolError("timeout", retryable=True) from None
        except PASS_THROUGH:
            raise
        except ToolError:
            raise
        except Exception:
            raise ToolError("tool_failed") from None
        if len(json.dumps(out, default=str)) > spec.max_result_bytes:
            raise ToolError("result_too_large")
        return out

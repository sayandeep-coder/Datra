"""Pydantic contracts: LLM outputs (router, SQL plan) and the versioned response envelope.

Chart specs are typed JSON (never HTML/JS). All numeric values come from SQL or
deterministic analytics output, never from the model.
"""
from __future__ import annotations

from enum import Enum
from typing import Literal, Optional, Union

from pydantic import BaseModel, Field, model_validator

SCHEMA_VERSION = "1.0"
Scalar = Union[str, int, float, bool, None]


class Intent(str, Enum):
    sql = "sql"
    rag = "rag"
    hybrid = "hybrid"
    clarification = "clarification"
    unsupported = "unsupported"


# ---------------------------------------------------------------- lenient coercion of model output
def _scalar(v):
    return v if isinstance(v, (str, int, float, bool)) or v is None else None


def _flat(d) -> dict:
    """Normalize a model-produced 'filters/params' object to {str: scalar}: nested objects are flattened, lists joined."""
    out: dict = {}
    if not isinstance(d, dict):
        return out
    for k, v in d.items():
        k = str(k)[:60]
        if isinstance(v, dict):
            for k2, v2 in v.items():
                if _scalar(v2) is not None or v2 is None:
                    out[f"{k}_{str(k2)[:40]}"] = v2
        elif isinstance(v, (list, tuple)):
            out[k] = ", ".join(str(x) for x in v)[:200]
        elif _scalar(v) is not None or v is None:
            out[k] = v
    return out


def _txt(v, n):
    if v is None:
        return None
    if isinstance(v, dict):  # e.g. {"start": "...", "end": "..."}
        v = "..".join(str(x) for x in v.values())
    elif isinstance(v, (list, tuple)):
        v = ", ".join(str(x) for x in v)
    return str(v)[:n]


def _strs(v, limit=20):
    if isinstance(v, str):
        v = [v]
    return [str(x)[:80] for x in v][:limit] if isinstance(v, (list, tuple)) else []


# ---------------------------------------------------------------- LLM outputs
class RouterDecision(BaseModel):
    intent: Intent
    reason: str = Field(default="", max_length=400)
    clarification_question: Optional[str] = Field(default=None, max_length=300)
    metric: Optional[str] = Field(default=None, max_length=80)
    filters: dict[str, Scalar] = Field(default_factory=dict)
    rag_query: Optional[str] = Field(default=None, max_length=300)
    rag_filters: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _coerce(cls, d):
        if not isinstance(d, dict):
            return d
        d = dict(d)
        if isinstance(d.get("intent"), str):
            d["intent"] = d["intent"].strip().lower()
        d["filters"] = _flat(d.get("filters"))
        rf = d.get("rag_filters")
        d["rag_filters"] = {str(k): str(v) for k, v in rf.items() if isinstance(v, (str, int, float))} if isinstance(rf, dict) else {}
        for k, n in (("reason", 400), ("clarification_question", 300), ("metric", 80), ("rag_query", 300)):
            d[k] = _txt(d.get(k), n) if d.get(k) is not None else (None if k != "reason" else "")
        return d

    @model_validator(mode="after")
    def _need_question(self):
        if self.intent == Intent.clarification and not self.clarification_question:
            raise ValueError("clarification intent requires clarification_question")
        return self


class SQLPlan(BaseModel):
    """Typed query plan. Either an approved template id or validated free SQL."""
    metric: str = Field(max_length=120)
    template_id: Optional[str] = None
    sql: Optional[str] = Field(default=None, max_length=4000)
    params: dict[str, Scalar] = Field(default_factory=dict)
    expected_columns: list[str] = Field(default_factory=list)
    entity: Optional[str] = None
    date_range: Optional[str] = None
    filters: dict[str, Scalar] = Field(default_factory=dict)
    grouping: list[str] = Field(default_factory=list)
    denominator: Optional[str] = None
    comparison: Optional[str] = None
    clarification: Optional[str] = Field(default=None, max_length=300)

    @model_validator(mode="before")
    @classmethod
    def _coerce(cls, d):
        if not isinstance(d, dict):
            return d
        d = dict(d)
        d["params"], d["filters"] = _flat(d.get("params")), _flat(d.get("filters"))
        d["expected_columns"], d["grouping"] = _strs(d.get("expected_columns")), _strs(d.get("grouping"))
        for k, n in (("metric", 120), ("entity", 200), ("date_range", 120), ("denominator", 200), ("comparison", 200), ("clarification", 300)):
            if k in d:
                d[k] = _txt(d[k], n)
        if d.get("metric") is None:
            d["metric"] = "result"
        for k in ("template_id", "sql"):
            if d.get(k) in ("", "null", "none"):
                d[k] = None
        return d

    @model_validator(mode="after")
    def _template_or_sql(self):
        if not self.clarification and not (self.template_id or self.sql):
            raise ValueError("plan needs template_id or sql (or a clarification question)")
        return self


class ComposeOutput(BaseModel):
    answer: str = Field(max_length=2000)
    follow_ups: list[str] = Field(default_factory=list, max_length=3)

    @model_validator(mode="before")
    @classmethod
    def _coerce(cls, d):
        if not isinstance(d, dict):
            return d
        d = dict(d)
        if d.get("answer") is not None:
            d["answer"] = str(d["answer"])[:2000]
        d["follow_ups"] = [x[:200] for x in _strs(d.get("follow_ups"), 3)]
        return d


# ---------------------------------------------------------------- response envelope
class Axis(BaseModel):
    label: str
    unit: Optional[str] = None
    type: Literal["category", "time", "numeric"] = "category"


class Series(BaseModel):
    name: str
    values: list[Optional[float]]


class ChartSpec(BaseModel):
    kind: Literal["line", "bar", "histogram", "box", "scatter", "kpi", "map"]
    title: str
    x: Optional[Axis] = None
    y: Optional[Axis] = None
    labels: list[str] = Field(default_factory=list)  # category / time labels or bin edges
    series: list[Series] = Field(default_factory=list)
    unit: Optional[str] = None
    notes: Optional[str] = None


class TableData(BaseModel):
    title: str
    columns: list[str]
    rows: list[list[Scalar]]
    total_rows: int
    truncated: bool = False


class Metric(BaseModel):
    name: str
    value: Optional[float]
    unit: Optional[str] = None
    description: Optional[str] = None


class Evidence(BaseModel):
    kind: Literal["sql", "document", "definition"]
    id: str
    summary: str
    score: Optional[float] = None
    detail: dict[str, Scalar] = Field(default_factory=dict)


class QuestionContext(BaseModel):
    session_id: str
    intent: Intent
    metric: Optional[str] = None
    filters: dict[str, Scalar] = Field(default_factory=dict)
    date_range: Optional[str] = None


class UsageInfo(BaseModel):
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    repairs: int = 0
    error_categories: list[str] = Field(default_factory=list)


class ResponseEnvelope(BaseModel):
    schema_version: str = SCHEMA_VERSION
    status: Literal["ok", "no_data", "clarification", "unsupported", "error"]
    answer: str
    metrics: list[Metric] = Field(default_factory=list)
    tables: list[TableData] = Field(default_factory=list)
    charts: list[ChartSpec] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    context: Optional[QuestionContext] = None
    follow_ups: list[str] = Field(default_factory=list)
    usage: UsageInfo = Field(default_factory=UsageInfo)

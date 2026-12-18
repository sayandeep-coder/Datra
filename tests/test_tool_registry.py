"""Allowlisted tool registry: allowlist, typed validation, timeouts, caps, SQL write rejection, credential redaction."""
import ast
import logging
import re
import time
import uuid
from pathlib import Path

import pytest

from intelligence import tool_registry as tr
from intelligence.schemas import ChartSpec, Metric
from intelligence.sql_validator import SQLRejected
from intelligence.tool_registry import ALLOWED_TOOLS, SPECS, ToolContext, ToolError, ToolRegistry, ToolSpec
from tests.backend_helpers import Admin, FakeIntelligence, make_app
from tests.test_ai_core import SQL_ROUTER, agent_for, plan, runner  # noqa: F401  (runner is a fixture)


@pytest.fixture
def reg(runner):
    return ToolRegistry(ToolContext(runner))


def test_the_allowlist_is_exactly_the_six_documented_tools():
    assert ALLOWED_TOOLS == {"discover_schema", "retrieve_documents", "execute_sql", "analyze_data", "generate_chart", "verify_results"}
    assert {s.name for s in SPECS} == set(ALLOWED_TOOLS)


@pytest.mark.parametrize("name", ["delete_conversation", "login", "read_file", "http_get", "run_sql", "shell", "get_env", "__import__", "", "EXECUTE_SQL"])
def test_unlisted_tools_are_refused_at_execution(reg, name):
    with pytest.raises(ToolError) as e:
        reg.call(name, {})
    assert e.value.code == "tool_not_allowed"


def test_registry_module_cannot_reach_files_network_processes_or_the_backend():
    tree = ast.parse(Path(tr.__file__).read_text(encoding="utf-8"))
    imported = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            imported |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
            imported.add(n.module.split(".")[0])
    assert not imported & {"os", "subprocess", "socket", "requests", "httpx", "urllib", "pathlib", "shutil", "backend", "psycopg", "sqlalchemy"}


def test_arguments_are_validated_strictly_and_errors_do_not_echo_values(reg):
    with pytest.raises(ToolError) as e:
        reg.call("execute_sql", {"template_id": "on_time_rate", "params": {}, "injected": "SECRET-123"})
    assert e.value.code.startswith("invalid_arguments") and "SECRET-123" not in str(e.value)
    with pytest.raises(ToolError):
        reg.call("retrieve_documents", {"query": "x", "top_k": 9999})
    with pytest.raises(ToolError):
        reg.call("analyze_data", {"result": {"columns": ["a"], "rows": "nope"}})
    with pytest.raises(ToolError):
        reg.call("verify_results", {"answer": "x" * 5000})


@pytest.mark.parametrize("sql", [
    "DELETE FROM datra.v_ai_orders", "DROP TABLE datra.orders", "UPDATE datra.v_ai_orders SET x = 1", "INSERT INTO datra.orders VALUES (1)",
    "TRUNCATE datra.orders", "SELECT 1; DELETE FROM datra.v_ai_orders", "SELECT * FROM datra.customers", "SELECT pg_sleep(30)",
    "COPY datra.v_ai_orders TO '/tmp/x'", "SELECT * FROM v_ai_orders; SELECT 1", "ALTER TABLE datra.orders ADD COLUMN z int",
    "SELECT * FROM datra_app.messages", "SELECT * FROM information_schema.tables",
])
def test_execute_sql_rejects_writes_unapproved_relations_and_chat_tables(reg, sql):
    with pytest.raises(SQLRejected):
        reg.call("execute_sql", {"sql": sql})


def test_execute_sql_runs_approved_templates_and_validated_selects(reg):
    out = reg.call("execute_sql", {"template_id": "avg_delivery_time", "params": {"start_date": "2024-01-01", "end_date": "2024-02-01"}})
    assert out["columns"] and out["rows"] and "v_ai_orders" in out["views"]
    free = reg.call("execute_sql", {"sql": "SELECT COUNT(*) AS n FROM datra.v_ai_orders"})
    assert free["columns"] == ["n"]
    with pytest.raises(SQLRejected):
        reg.call("execute_sql", {"template_id": "no_such_template"})


def test_a_model_proposed_write_never_reaches_the_database_through_the_agent(runner):
    bad = {"metric": "x", "sql": "DROP TABLE datra.orders", "params": {}}
    agent = agent_for(runner, router=SQL_ROUTER, sql_plan=bad, sql_repair=bad)
    env = agent.ask("Average delivery time in January 2024?", uuid.uuid4().hex)
    assert env.status == "error" and "sql_error" in " ".join(env.warnings)
    assert runner.run  # the in-memory mirror is intact: a follow-up approved query still works
    ok = agent_for(runner, router=SQL_ROUTER, sql_plan=plan("avg_delivery_time")).ask("Average delivery time in January 2024?", uuid.uuid4().hex)
    assert ok.status == "ok"


def test_analysis_and_chart_tools_return_typed_payloads(reg):
    rs = {"columns": ["month", "avg_minutes"], "rows": [["2024-01", 20.0], ["2024-02", 22.0], ["2024-03", 21.0]], "truncated": False, "elapsed_ms": 1}
    a = reg.call("analyze_data", {"result": rs, "title": "t"})
    [Metric.model_validate(m) for m in a["metrics"]]
    assert a["tables"][0]["total_rows"] == 3 and a["facts"]["row_count"] == 3
    charts = reg.call("generate_chart", {"result": rs, "title": "t"})["charts"]
    assert charts and ChartSpec.model_validate(charts[0]).kind == "line"


def test_verify_results_flags_untraced_numbers_and_causal_language(reg):
    ok = reg.call("verify_results", {"answer": "Average was 20.09 minutes.", "fact_values": [20.09]})
    assert ok == {"ok": True, "problems": []}
    bad = reg.call("verify_results", {"answer": "It was 99.5 minutes because of rain.", "fact_values": [20.09]})
    assert bad["ok"] is False and any(p.startswith("untraced_number") for p in bad["problems"])


class _SecretRetriever:
    def search(self, query, k, filters=None):
        return [{"chunk_id": "knowledge:x#0", "doc_id": "knowledge:x", "text": "Reach me at priya@example.com or +91 98765 43210; key sk-ant-api03-ABCDEFGHIJKLMNOP1234567890 and postgresql://admin:hunter2@db.example.com/prod",
                 "score": 0.9, "metadata": {}, "source_ref": "knowledge/x.md", "duplicate_count": 0}]


def test_retrieved_text_is_scrubbed_of_contacts_and_credentials():
    out = ToolRegistry(ToolContext(None, _SecretRetriever())).call("retrieve_documents", {"query": "contact"})
    text = out["chunks"][0]["text"]
    for secret in ("priya@example.com", "98765", "sk-ant-api03", "hunter2", "postgresql://"):
        assert secret not in text


def test_retrieval_without_an_index_is_a_typed_unavailable_error(runner):
    with pytest.raises(ToolError) as e:
        ToolRegistry(ToolContext(runner)).call("retrieve_documents", {"query": "x"})
    assert e.value.code == "unavailable"


def _spec(fn, timeout=None, cap=10_000):
    from pydantic import BaseModel

    class In(BaseModel):
        pass

    return ToolSpec("discover_schema", "t", In, fn, timeout, cap)


def test_timeouts_result_caps_and_unexpected_failures_are_contained():
    slow = ToolRegistry(ToolContext(None), (_spec(lambda ctx, a: time.sleep(1) or {}, timeout=0.05),))
    with pytest.raises(ToolError) as e:
        slow.call("discover_schema", {})
    assert e.value.code == "timeout" and e.value.retryable
    big = ToolRegistry(ToolContext(None), (_spec(lambda ctx, a: {"x": "y" * 50_000}, cap=1000),))
    with pytest.raises(ToolError) as e:
        big.call("discover_schema", {})
    assert e.value.code == "result_too_large"

    def boom(ctx, a):
        raise RuntimeError("password=hunter2 at postgres://u:p@h/db")

    err = ToolRegistry(ToolContext(None), (_spec(boom),))
    with pytest.raises(ToolError) as e:
        err.call("discover_schema", {})
    assert e.value.code == "tool_failed" and "hunter2" not in str(e.value) and e.value.__cause__ is None


def test_describe_lists_schemas_and_limits_but_no_payloads(reg):
    d = {t["name"]: t for t in reg.describe()}
    assert set(d) == set(ALLOWED_TOOLS) and d["execute_sql"]["timeout_s"] and d["execute_sql"]["input_schema"]["additionalProperties"] is False


# ------------------------------------------------------------------ privacy at the API boundary
def test_contact_data_in_a_question_is_redacted_before_storage_and_before_the_model():
    app, repo, intel = make_app()
    a = Admin(app)
    cid = a.new_chat()
    a.ask(cid, "Orders for priya.sharma@example.com phone +91 98765 43210 in 2024-03-05?")
    stored = repo.get_message(next(iter(repo.runs.values()))["user_message_id"])["text"]
    sent = intel.calls[0][0]
    for secret in ("priya.sharma@example.com", "98765"):
        assert secret not in stored and secret not in sent
    assert "2024-03-05" in stored  # ISO dates survive redaction


def test_logs_never_contain_query_strings_bodies_or_exception_text(caplog):
    app, repo, intel = make_app(intel=FakeIntelligence(fail=True))
    a = Admin(app)
    cid = a.new_chat()
    with caplog.at_level(logging.INFO):
        a.client.get("/api/v1/conversations?q=private-search-term", headers={"X-Request-ID": "trace-request-0001"})
        a.ask(cid, "a confidential question about Mumbai revenue")
    logs = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("datra"))  # the server's own loggers
    assert "datra.access" in {r.name for r in caplog.records} and "private-search-term" not in logs and "confidential" not in logs and "hunter" not in logs
    assert "postgres://" not in logs and "boom" not in logs and "RuntimeError" in logs  # class name only
    assert "trace-request-0001" in logs and "datra_session" not in logs and a.csrf not in logs

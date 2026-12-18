"""Query execution: independent protections around validated SQL.

PgQueryRunner: read-only transaction, statement/lock timeouts, EXPLAIN cost
ceiling, row cap, parameter binding by psycopg. Intended to connect with the
dedicated read-only role (DATABASE_URL). Errors are mapped to sanitized
categories; SQL parameters, connection strings and stack traces never leave
this module.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Callable, Protocol

from .settings import Budget
from .sql_validator import SQLRejected, ValidatedQuery, validate, validate_params


class QueryError(RuntimeError):
    """Sanitized execution error: `category` is a short code, never raw DB text."""

    def __init__(self, category: str):
        super().__init__(category)
        self.category = category


@dataclass
class QueryResult:
    columns: list
    rows: list  # list[tuple], JSON-friendly scalars
    truncated: bool = False
    elapsed_ms: int = 0
    sql: str = ""
    views: tuple = ()
    meta: dict = field(default_factory=dict)


class QueryRunner(Protocol):
    def run(self, query: ValidatedQuery, params: dict) -> QueryResult: ...


def jsonable(v):
    if isinstance(v, Decimal):
        return float(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def execute_checked(runner: QueryRunner, sql: str, params: dict | None = None, budget: Budget | None = None) -> QueryResult:
    """Validate then run. Raises SQLRejected (validator) or QueryError (execution)."""
    budget = budget or Budget()
    params = validate_params(params or {})
    query = validate(sql, params, budget)
    result = runner.run(query, {k: params[k] for k in query.placeholders})
    result.sql = query.sql
    result.views = query.views
    return result


_SQLSTATE_CATEGORY = {
    "57014": "timeout",           # query_canceled (statement_timeout)
    "55P03": "lock_timeout",
    "42501": "permission_denied",  # least privilege doing its job
    "42703": "unknown_column",
    "42P01": "unknown_relation",
    "42601": "syntax_error",
    "22007": "bad_value",
    "22008": "bad_value",
    "22P02": "bad_value",
    "25006": "read_only_violation",
}


class PgQueryRunner:
    """psycopg-based runner. `connect` must return a connection to the read-only role."""

    def __init__(self, connect: Callable, budget: Budget | None = None):
        self.connect = connect
        self.budget = budget or Budget()

    def run(self, query: ValidatedQuery, params: dict) -> QueryResult:
        import psycopg

        t0 = time.perf_counter()
        try:
            with self.connect() as conn:
                conn.read_only = True  # BEGIN READ ONLY (psycopg sets it for the transaction)
                with conn.cursor() as cur:
                    cur.execute(f"SET LOCAL statement_timeout = {int(self.budget.query_timeout_ms)}")
                    cur.execute("SET LOCAL lock_timeout = 1000")
                    cur.execute("SET LOCAL idle_in_transaction_session_timeout = 15000")
                    cur.execute("EXPLAIN (FORMAT JSON) " + query.sql, params)
                    plan = cur.fetchone()[0]
                    plan = plan[0]["Plan"] if isinstance(plan, list) else plan["Plan"]
                    cost = float(plan.get("Total Cost", 0))
                    if cost > self.budget.max_plan_cost:
                        raise QueryError("cost_policy")
                    cur.execute(query.sql, params)
                    cols = [d.name for d in cur.description]
                    fetched = cur.fetchmany(self.budget.max_rows + 1)
                conn.rollback()
        except QueryError:
            raise
        except psycopg.Error as exc:
            raise QueryError(_SQLSTATE_CATEGORY.get(getattr(exc, "sqlstate", None) or "", "database_error")) from None
        except Exception:
            raise QueryError("connection_error") from None
        truncated = len(fetched) > self.budget.max_rows
        rows = [tuple(jsonable(v) for v in r) for r in fetched[: self.budget.max_rows]]
        return QueryResult(cols, rows, truncated, int((time.perf_counter() - t0) * 1000), meta={"plan_cost": cost})

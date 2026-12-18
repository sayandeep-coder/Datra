import pytest

from intelligence.sql_validator import SQLRejected, validate, validate_params
from intelligence.templates import TEMPLATES
from datetime import date

GOOD = [
    ("SELECT AVG(order_to_delivery_minutes) AS a FROM datra.v_ai_orders WHERE order_date >= :s AND order_date < :e", {"s": "2024-01-01", "e": "2024-02-01"}),
    ("WITH m AS (SELECT order_month, SUM(order_total) AS rev FROM datra.v_ai_orders GROUP BY 1) "
     "SELECT order_month, rev, rev / NULLIF(LAG(rev) OVER (ORDER BY order_month), 0) - 1 AS g FROM m ORDER BY 1", {}),
    ("SELECT ROUND(AVG(order_total)::numeric, 2) AS a, COUNT(*) FILTER (WHERE delivery_status = 'On Time') AS n FROM datra.v_ai_orders", {}),
    ("SELECT EXTRACT(HOUR FROM order_date) AS h, COUNT(*) FROM datra.v_ai_orders GROUP BY 1", {}),
    ("SELECT area, AVG(rating) AS a FROM datra.v_ai_feedback GROUP BY area HAVING COUNT(*) >= :n ORDER BY a LIMIT :l", {"n": 5, "l": 10}),
    ("SELECT o.area, COUNT(*) AS c FROM datra.v_ai_orders o JOIN datra.v_ai_order_weather w ON w.order_id = o.order_id GROUP BY o.area", {}),
    ("SELECT PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY order_total) FROM datra.v_ai_orders", {}),
    ("SELECT 1 AS x FROM datra.v_ai_orders UNION ALL SELECT 2 FROM datra.v_ai_feedback", {}),
]

BAD = [
    ("SELECT pg_sleep(5) FROM datra.v_ai_orders", "function_not_allowed"),
    ("SELECT * INTO x FROM datra.v_ai_orders", "select_into"),
    ("SELECT * FROM datra.v_ai_orders FOR UPDATE", "locking_clause"),
    ("WITH d AS (DELETE FROM datra.orders RETURNING *) SELECT * FROM d", "write_statement"),
    ("SELECT 1 FROM datra.v_ai_orders; DROP TABLE x", "multiple_statements"),
    ("INSERT INTO datra.orders VALUES (1)", "not_a_select"),
    ("UPDATE datra.orders SET order_total = 0", "not_a_select"),
    ("DELETE FROM datra.orders", "not_a_select"),
    ("DROP TABLE datra.orders", "not_a_select"),
    ("TRUNCATE datra.orders", "not_a_select"),
    ("COPY datra.v_ai_orders TO STDOUT", "not_a_select"),
    ("SELECT * FROM datra.v_ai_orders a CROSS JOIN datra.v_ai_feedback b", "cross_or_natural_join"),
    ("SELECT * FROM datra.v_ai_orders a, datra.v_ai_feedback b", "join_without_condition"),
    ("SELECT * FROM datra.v_ai_orders a JOIN datra.v_ai_feedback b ON true", "join_without_condition"),
    ("SELECT * FROM datra.v_ai_orders NATURAL JOIN datra.v_ai_feedback", "cross_or_natural_join"),
    ("SELECT * FROM pg_catalog.pg_tables", "relation_not_allowed"),
    ("SELECT * FROM information_schema.tables", "relation_not_allowed"),
    ("SELECT * FROM datra.customers", "relation_not_allowed"),
    ("SELECT * FROM datra.orders", "relation_not_allowed"),
    ("SELECT * FROM datra.knowledge_chunks", "relation_not_allowed"),
    ("SELECT * FROM v_ai_orders", "relation_not_allowed"),
    ("SELECT customer_name FROM datra.v_ai_orders", "unknown_column"),
    ("SELECT customer_id FROM datra.v_ai_orders", "unknown_column"),
    ("SELECT x.order_id FROM datra.v_ai_orders o", "unknown_qualifier"),
    ("SELECT o.nope FROM datra.v_ai_orders o", "unknown_column"),
    ("SELECT generate_series(1, 100000000) FROM datra.v_ai_orders", None),
    ("SELECT current_setting('server_version') FROM datra.v_ai_orders", "function_not_allowed"),
    ("SELECT lo_import('/etc/passwd') FROM datra.v_ai_orders", "function_not_allowed"),
    ("SELECT version() FROM datra.v_ai_orders", None),
    ("SELECT 1 FROM datra.v_ai_orders -- hidden", "comments_not_allowed"),
    ("SELECT /* x */ 1 FROM datra.v_ai_orders", "comments_not_allowed"),
    ("SELECT * FROM datra.v_ai_orders WHERE order_id = :missing", "missing_param"),
    ("SELECT 1", "no_approved_relation"),
    ("", "empty_sql"),
    ("SELEC FROM", None),
    ("SELECT * FROM generate_series(1,10)", None),
    ("SELECT * FROM datra.v_ai_orders WHERE area ~ '(a+)+$'", None),
]


@pytest.mark.parametrize("sql,params", GOOD)
def test_valid_queries_pass_and_bind_placeholders(sql, params):
    v = validate(sql, params)
    assert ";" not in v.sql
    for name in v.placeholders:
        assert f"%({name})s" in v.sql  # psycopg-bound, never interpolated


@pytest.mark.parametrize("sql,code", BAD)
def test_unsafe_queries_rejected(sql, code):
    with pytest.raises(SQLRejected) as e:
        validate(sql, {})
    if code:
        assert e.value.code == code


def test_all_templates_validate():
    for t in TEMPLATES:
        params = {k: (date(2024, 1, 1) if v.type == "date" else v.default) for k, v in t.params.items()}
        validate(t.sql, params)


def test_user_values_stay_out_of_sql_text():
    v = validate("SELECT COUNT(*) AS n FROM datra.v_ai_orders WHERE area = :a", {"a": "Pune'; DROP TABLE x;--"})
    assert "DROP" not in v.sql and "%(a)s" in v.sql
    assert validate_params({"a": "Pune'; DROP TABLE x;--"})["a"].startswith("Pune")  # bound as data


def test_param_validation():
    with pytest.raises(SQLRejected):
        validate_params({"x": [1, 2]})
    with pytest.raises(SQLRejected):
        validate_params({"Bad-Name": 1})
    with pytest.raises(SQLRejected):
        validate_params({"x": "a" * 500})


def test_length_and_subquery_limits():
    with pytest.raises(SQLRejected):
        validate("SELECT " + "1 + " * 3000 + "1 FROM datra.v_ai_orders", {})

import json
import re

import pandas as pd
import pytest

from analytics import ingestion, metrics
from analytics.config import SPECS
from analytics.weather import OpenMeteoClient, collect, order_hour_ranges
from database import migrate
from database.connection import sanitize, safe_error
from database.loaders import upsert_sql


# ---- migrations / SQL safety
def test_migrations_ordered_and_non_destructive():
    mig = migrate.list_migrations()
    names = [m[0] for m in mig]
    assert names == sorted(names) and names[0].startswith("001_")
    for name, _, sql in mig:
        assert migrate.forbidden_statements(sql) == [], name


def test_schema_has_no_pii_columns():
    sql = "".join(m[2] for m in migrate.list_migrations()).lower()
    for col in ("customer_name", "email", "phone", "address"):
        assert not re.search(rf"\b{col}\b\s+(text|varchar)", sql)


def test_every_spec_table_in_schema():
    all_sql = "".join(m[2] for m in migrate.list_migrations())
    sql = migrate.list_migrations()[0][2]
    for spec in SPECS:
        assert f"datra.{spec.name} (" in sql
        for col in spec.out_columns:
            assert re.search(rf"\b{col}\b", all_sql), (spec.name, col)


def test_upsert_has_conflict_clause_and_no_destructive_sql():
    text = upsert_sql("orders", ["order_id", "customer_id"], ("order_id",)).as_string(None)
    assert "ON CONFLICT" in text and "DROP" not in text and "TRUNCATE" not in text


# ---- secrets hygiene
def test_error_sanitizing_hides_urls():
    msg = "connection to postgresql://user:pw@host/db failed\nsecond line"
    assert "pw" not in sanitize(msg) and "postgresql://" not in sanitize(msg)
    assert "pw" not in safe_error(RuntimeError(msg))


def test_env_example_has_only_empty_values():
    from pathlib import Path
    p = Path(__file__).resolve().parent.parent / ".env.example"
    if p.exists():  # the owner creates this file
        for line in p.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                assert line.split("=", 1)[1].strip() == ""


# ---- ingestion
def test_discover_inputs_conflict(tmp_path):
    (tmp_path / "raw").mkdir()
    (tmp_path / "blinkit_orders.csv").write_text("a\n1\n")
    (tmp_path / "raw" / "blinkit_orders.csv").write_text("a\n2\n")
    with pytest.raises(ingestion.InputConflictError):
        ingestion.discover_inputs(data_dir=tmp_path, raw_dir=tmp_path / "raw")


def test_discover_inputs_missing_is_none(tmp_path):
    found = ingestion.discover_inputs(data_dir=tmp_path, raw_dir=tmp_path / "raw")
    assert all(v is None for v in found.values())


def test_profile_counts(raw):
    spec = next(s for s in SPECS if s.name == "customers")
    p = ingestion.profile_table(spec, raw["customers"])
    assert p["rows"] == 3 and p["key_duplicates"] == 1
    assert "min" not in p["cols"]["email"]  # no value summaries for PII text


# ---- metrics
def test_metrics_definitions_and_no_double_count(cleaned):
    acc, _, _ = cleaned
    res = metrics.compute_all(acc)
    head = res["headline"][0].iloc[0]
    assert head["order_count"] == 2
    assert head["delivered_sales_inr"] == 350.0
    assert head["avg_order_value_inr"] == 175.0
    assert head["on_time_rate"] == 0.5
    cat = res["category_sales"][0].set_index("category")["sales_inr"]
    assert cat["Fruits & Vegetables"] == 300.0 and cat["Dairy"] == 50.0
    for _, d in res.values():
        assert all(d[k] for k in ("denominator", "unit", "filters", "source", "date_range"))
    assert "Cancellation" in res["status_distribution"][1]["filters"]


# ---- weather (mocked network)
class FakeResp:
    def __init__(self, data, status=200):
        self._d, self.status_code = data, status

    def json(self):
        return self._d

    def raise_for_status(self):
        pass


class FakeSession:
    def __init__(self):
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params)))
        if "geocoding" in url:
            name = params["name"]
            res = {"Pune": [{"name": "Pune", "country_code": "IN", "latitude": 18.5, "longitude": 73.8, "timezone": "Asia/Kolkata", "id": 1}],
                   "Aurangabad": [{"name": "Aurangabad", "country_code": "IN", "latitude": 1, "longitude": 1, "id": 2},
                                  {"name": "Aurangabad", "country_code": "IN", "latitude": 2, "longitude": 2, "id": 3}]}.get(name, [])
            return FakeResp({"results": res})
        times = [f"2024-01-01T{h:02d}:00" for h in range(24)]
        n = len(times)
        return FakeResp({"timezone": "Asia/Kolkata", "hourly": {"time": times, "temperature_2m": [20.0] * n, "precipitation": [0.0] * n,
                                                                 "relative_humidity_2m": [50] * n, "wind_speed_10m": [5.0] * n, "weather_code": [1] * n}})


def test_weather_matching_cache_and_privacy(tmp_path):
    session = FakeSession()
    client = OpenMeteoClient(tmp_path, session=session, delay_s=0, sleep=lambda s: None)
    orders = pd.DataFrame({"customer_id": [1, 2, 3], "order_date": pd.to_datetime(["2024-01-01 10:20:00", "2024-01-01 11:05:00", "2024-01-01 12:00:00"])})
    customers = pd.DataFrame({"customer_id": [1, 2, 3], "area": ["Pune", "Aurangabad", "Nowhere"]})
    master, hist = collect(order_hour_ranges(orders, customers), client)
    assert master.set_index("area")["status"].to_dict() == {"Aurangabad": "ambiguous", "Nowhere": "not_found", "Pune": "matched"}
    assert list(hist["observed_at"]) == [pd.Timestamp("2024-01-01 10:00")]  # only order hours kept
    for _, params in session.calls:  # nothing but names, coordinates and dates leave the machine
        assert not ({"customer_id", "order_id"} & set(params))
        assert set(params) <= {"name", "count", "language", "countryCode", "latitude", "longitude", "start_date", "end_date", "hourly", "timezone"}
    n = len(session.calls)
    collect(order_hour_ranges(orders, customers), client)
    assert len(session.calls) == n  # second run served from cache


def test_processed_csv_dates_are_iso(cleaned, tmp_path):
    from analytics.pipeline import write_outputs
    acc, rej, manifest = cleaned
    write_outputs(acc, rej, manifest, tmp_path / "p", tmp_path / "r")
    for name, col in (("inventory_daily", "stock_date"), ("inventory_alternate", "period_month")):
        v = pd.read_csv(tmp_path / "p" / f"{name}.csv", dtype=str)[col].dropna()
        assert v.str.fullmatch(r"\d{4}-\d{2}-\d{2}").all(), name


def test_weather_loader_restores_integer_columns():
    from database.weather_loader import MASTER_COLS, HIST_COLS, _rows, prepare
    master = pd.DataFrame({"location_id": [1.0], "area": ["Pune"], "status": ["matched"], "latitude": [18.5], "longitude": [73.8],
                           "timezone": ["Asia/Kolkata"], "admin1": [None], "geonames_id": [1279335.0], "source": ["x"]})
    hist = pd.DataFrame({"area": ["Pune"], "observed_at": ["2024-01-01 10:00:00"], "timezone": ["Asia/Kolkata"], "temperature_c": [20.0],
                         "rainfall_mm": [0.0], "humidity_pct": [50.0], "wind_speed_kmh": [5.0], "weather_code": [3.0], "source": ["x"]})
    m, h = prepare(master, hist)
    assert _rows(m, MASTER_COLS)[0][7] == 1279335 and isinstance(_rows(m, MASTER_COLS)[0][7], int)
    assert _rows(h, HIST_COLS)[0][7] == 3 and isinstance(_rows(h, HIST_COLS)[0][7], int)
    assert _rows(m, MASTER_COLS)[0][6] is None

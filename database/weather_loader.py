"""Owner-run loader for the optional weather enrichment tables (idempotent upserts)."""
from __future__ import annotations

import argparse

import pandas as pd

from analytics.config import SCHEMA, SUPPLEMENTARY_DIR

MASTER_COLS = ["location_id", "area", "status", "latitude", "longitude", "timezone", "admin1", "geonames_id", "source"]
HIST_COLS = ["area", "observed_at", "timezone", "temperature_c", "rainfall_mm", "humidity_pct", "wind_speed_kmh", "weather_code", "source"]


def prepare(master: pd.DataFrame, hist: pd.DataFrame):
    """CSV round-trips turn integer columns into floats; restore them before COPY."""
    master, hist = master.copy(), hist.copy()
    for col in ("location_id", "geonames_id"):
        master[col] = master[col].astype("Int64")
    hist["weather_code"] = hist["weather_code"].astype("Int64")
    return master, hist


def _rows(df: pd.DataFrame, cols: list) -> list:
    df = df[cols].astype(object)
    return [tuple(None if pd.isna(v) else v for v in r) for r in df.itertuples(index=False, name=None)]


def load_weather(conn, master: pd.DataFrame, hist: pd.DataFrame) -> dict:
    with conn.cursor() as cur:
        cur.execute(f"CREATE TEMP TABLE stg_loc (LIKE {SCHEMA}.location_master INCLUDING DEFAULTS) ON COMMIT DROP")
        with cur.copy(f"COPY stg_loc ({', '.join(MASTER_COLS)}) FROM STDIN") as cp:
            for r in _rows(master, MASTER_COLS):
                cp.write_row(r)
        # location_id from the file is only a staging id; the database keeps its own id per area.
        cur.execute(
            f"INSERT INTO {SCHEMA}.location_master (location_id, area, status, latitude, longitude, timezone, admin1, geonames_id, source) "
            f"SELECT s.location_id + coalesce((SELECT max(location_id) FROM {SCHEMA}.location_master), 0), "
            "s.area, s.status, s.latitude, s.longitude, s.timezone, s.admin1, s.geonames_id, s.source FROM stg_loc s "
            "ON CONFLICT (area) DO UPDATE SET status = EXCLUDED.status, latitude = EXCLUDED.latitude, "
            "longitude = EXCLUDED.longitude, timezone = EXCLUDED.timezone, admin1 = EXCLUDED.admin1, "
            "geonames_id = EXCLUDED.geonames_id, source = EXCLUDED.source")
        locs = cur.rowcount
        cur.execute(f"CREATE TEMP TABLE stg_wx (area text, observed_at timestamp, timezone text, temperature_c numeric, "
                    "rainfall_mm numeric, humidity_pct numeric, wind_speed_kmh numeric, weather_code smallint, source text) ON COMMIT DROP")
        with cur.copy(f"COPY stg_wx ({', '.join(HIST_COLS)}) FROM STDIN") as cp:
            for r in _rows(hist, HIST_COLS):
                cp.write_row(r)
        cur.execute(
            f"INSERT INTO {SCHEMA}.weather_history (location_id, observed_at, timezone, temperature_c, rainfall_mm, humidity_pct, wind_speed_kmh, weather_code, source) "
            f"SELECT l.location_id, w.observed_at, w.timezone, w.temperature_c, w.rainfall_mm, w.humidity_pct, w.wind_speed_kmh, w.weather_code, w.source "
            f"FROM stg_wx w JOIN {SCHEMA}.location_master l ON l.area = w.area "
            "ON CONFLICT (location_id, observed_at) DO UPDATE SET temperature_c = EXCLUDED.temperature_c, "
            "rainfall_mm = EXCLUDED.rainfall_mm, humidity_pct = EXCLUDED.humidity_pct, "
            "wind_speed_kmh = EXCLUDED.wind_speed_kmh, weather_code = EXCLUDED.weather_code")
        return {"locations_upserted": locs, "weather_rows_upserted": cur.rowcount}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--yes", action="store_true", help="confirm writing to the development database")
    args = ap.parse_args(argv)
    master = pd.read_csv(SUPPLEMENTARY_DIR / "location_master.csv")
    hist = pd.read_csv(SUPPLEMENTARY_DIR / "weather_history.csv")
    master, hist = prepare(master, hist)
    print(f"Planned: {len(master)} locations, {len(hist):,} weather rows")
    if not args.yes:
        print("Dry run. Re-run with --yes to write.")
        return 0
    from .connection import get_connection, safe_error

    try:
        with get_connection(env_var="MIGRATION_DATABASE_URL", fallback="DATABASE_URL") as conn:
            print(load_weather(conn, master, hist))
    except Exception as exc:
        print(f"FAILED (rolled back): {safe_error(exc)}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

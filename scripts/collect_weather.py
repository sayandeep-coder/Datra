"""Owner-run, optional: geocode areas and fetch hourly weather from Open-Meteo.

Sends ONLY generic area names, coordinates and dates (never names, contacts, addresses,
customer IDs or order IDs). Cached under data/supplementary/cache. Non-commercial use only.
  python -m scripts.collect_weather --max-locations 20      # small trial first
"""
import argparse

import pandas as pd

from analytics import config
from analytics.weather import OpenMeteoClient, collect, order_hour_ranges


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--max-locations", type=int, default=None)
    ap.add_argument("--delay", type=float, default=0.5, help="seconds between network calls")
    args = ap.parse_args(argv)
    d = config.PROCESSED_DIR
    orders = pd.read_csv(d / "orders.csv", parse_dates=["order_date"])
    customers = pd.read_csv(d / "customers.csv")
    ranges = order_hour_ranges(orders, customers)
    client = OpenMeteoClient(config.SUPPLEMENTARY_DIR / "cache", delay_s=args.delay)
    master, hist = collect(ranges, client, args.max_locations)
    config.SUPPLEMENTARY_DIR.mkdir(parents=True, exist_ok=True)
    master.to_csv(config.SUPPLEMENTARY_DIR / "location_master.csv", index=False)
    hist.to_csv(config.SUPPLEMENTARY_DIR / "weather_history.csv", index=False)
    print(master["status"].value_counts().to_dict(), f"weather rows: {len(hist):,}; network calls: {client.network_calls}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

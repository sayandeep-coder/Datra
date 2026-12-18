"""Optional Open-Meteo enrichment (geocoding + hourly historical weather).

Privacy: only generic area/city names and coordinates/dates are sent. Never
names, contact data, addresses, customer IDs or order IDs. Responses are
cached on disk by request; quotas are honoured with a delay, timeout and
retries. Uncertain matches stay unresolved; nothing is fabricated.
Non-commercial use only; attribution: https://open-meteo.com/ (CC BY 4.0).
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import pandas as pd
import requests

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
HOURLY_VARS = ["temperature_2m", "precipitation", "relative_humidity_2m", "wind_speed_10m", "weather_code"]
TIMEOUT_S = 30
RETRIES = 3


class OpenMeteoClient:
    def __init__(self, cache_dir: Path, session=None, delay_s: float = 0.3, sleep=time.sleep):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.session = session or requests.Session()
        self.delay_s = delay_s
        self._sleep = sleep
        self.network_calls = 0

    def _get(self, url: str, params: dict) -> dict:
        key = hashlib.sha256((url + json.dumps(params, sort_keys=True)).encode()).hexdigest()[:32]
        path = self.cache_dir / f"{key}.json"
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
        last = None
        for attempt in range(RETRIES):
            try:
                self._sleep(self.delay_s)
                self.network_calls += 1
                resp = self.session.get(url, params=params, timeout=TIMEOUT_S)
                if resp.status_code == 429 or resp.status_code >= 500:
                    last = f"HTTP {resp.status_code}"
                    self._sleep(2 ** attempt * 2)
                    continue
                resp.raise_for_status()
                data = resp.json()
                path.write_text(json.dumps(data), encoding="utf-8")
                return data
            except requests.RequestException as exc:  # sanitized: class name only
                last = type(exc).__name__
                self._sleep(2 ** attempt)
        raise RuntimeError(f"Open-Meteo request failed after {RETRIES} attempts ({last})")

    def geocode(self, name: str) -> dict:
        """Resolve an area name; unresolved unless exactly one Indian exact-name candidate."""
        data = self._get(GEOCODE_URL, {"name": name, "count": 10, "language": "en", "countryCode": "IN"})
        cands = [r for r in data.get("results", []) if r.get("country_code") == "IN"
                 and str(r.get("name", "")).strip().lower() == name.strip().lower()]
        if len(cands) == 1:
            r = cands[0]
            return {"area": name, "status": "matched", "latitude": r["latitude"], "longitude": r["longitude"],
                    "timezone": r.get("timezone", "Asia/Kolkata"), "admin1": r.get("admin1"), "geonames_id": r.get("id"),
                    "source": "open-meteo-geocoding"}
        status = "ambiguous" if len(cands) > 1 else "not_found"
        return {"area": name, "status": status, "latitude": None, "longitude": None, "timezone": None,
                "admin1": None, "geonames_id": None, "source": "open-meteo-geocoding"}

    def hourly_weather(self, lat: float, lon: float, start: str, end: str) -> pd.DataFrame:
        data = self._get(ARCHIVE_URL, {
            "latitude": round(lat, 4), "longitude": round(lon, 4), "start_date": start, "end_date": end,
            "hourly": ",".join(HOURLY_VARS), "timezone": "Asia/Kolkata"})
        h = data["hourly"]
        df = pd.DataFrame({
            "observed_at": pd.to_datetime(h["time"]),
            "temperature_c": h["temperature_2m"],
            "rainfall_mm": h["precipitation"],
            "humidity_pct": h["relative_humidity_2m"],
            "wind_speed_kmh": h["wind_speed_10m"],
            "weather_code": h["weather_code"],
        })
        df["timezone"] = data.get("timezone", "Asia/Kolkata")
        return df


def order_hour_ranges(orders: pd.DataFrame, customers: pd.DataFrame) -> dict:
    """{area: (start_date, end_date, set_of_order_hours)} from processed tables.

    Only area names and dates leave this function; no IDs are sent anywhere.
    """
    m = orders[["customer_id", "order_date"]].merge(customers[["customer_id", "area"]], on="customer_id")
    out = {}
    for area, g in m.groupby("area"):
        hours = g["order_date"].dt.floor("h")
        out[area] = (f"{hours.min():%Y-%m-%d}", f"{hours.max():%Y-%m-%d}", set(hours))
    return out


def collect(area_ranges: dict, client: OpenMeteoClient, max_locations: int | None = None):
    """Geocode areas, fetch weather for matched ones, keep only rows at order hours."""
    areas = sorted(a for a in area_ranges if isinstance(a, str) and a.strip())
    if max_locations:
        areas = areas[:max_locations]
    locs, weather = [], []
    for a in areas:
        loc = client.geocode(a)
        locs.append(loc)
        if loc["status"] != "matched":
            continue
        start, end, hours = area_ranges[a]
        w = client.hourly_weather(loc["latitude"], loc["longitude"], start, end)
        w = w[w["observed_at"].isin(hours)].copy()
        w.insert(0, "area", a)
        w["source"] = "open-meteo-archive"
        weather.append(w)
    master = pd.DataFrame(locs)
    master.insert(0, "location_id", range(1, len(master) + 1))
    hist = pd.concat(weather, ignore_index=True) if weather else pd.DataFrame()
    return master, hist

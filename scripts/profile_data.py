"""Offline: profile the input CSVs -> reports/data_profile.md. python -m scripts.profile_data"""
from analytics.pipeline import run_profile


def main() -> int:
    profiles = run_profile()
    for p in profiles:
        print(f"{p['table']}: " + ("MISSING FILE" if p.get("rows") is None else f"{p['rows']:,} rows"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

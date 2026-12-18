"""Offline: clean/validate -> data/processed, data/rejects, reports/data_quality_report.md.
python -m scripts.clean_data"""
from analytics.pipeline import run_clean


def main() -> int:
    manifest = run_clean()
    for t, m in manifest.items():
        print(f"{t}: source={m['source_rows']:,} accepted={m['accepted_rows']:,} rejected={m['rejected_rows']:,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

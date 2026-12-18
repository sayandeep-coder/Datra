"""Offline: compute KPIs from data/processed -> reports/kpi_report.md + reports/kpi/*.csv.
python -m scripts.run_metrics"""
import pandas as pd

from analytics import config
from analytics.config import SPECS
from analytics.metrics import compute_all, kpi_markdown


def load_processed() -> dict:
    tables = {}
    for spec in SPECS:
        path = config.PROCESSED_DIR / f"{spec.name}.csv"
        if not path.is_file():
            continue
        df = pd.read_csv(path)
        kinds = {spec.rename.get(c, c): k for c, k in spec.columns.items()}
        kinds.update(spec.derived)
        for name, kind in kinds.items():
            if kind.startswith(("date", "ts")) and name in df.columns:
                df[name] = pd.to_datetime(df[name])  # processed CSVs are ISO
        tables[spec.name] = df
    return tables


def main() -> int:
    tables = load_processed()
    if "orders" not in tables:
        print("No processed data found. Run: python -m scripts.clean_data")
        return 1
    results = compute_all(tables)
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out = config.REPORTS_DIR / "kpi"
    out.mkdir(exist_ok=True)
    for name, (df, _) in results.items():
        df.to_csv(out / f"{name}.csv", index=False)
    (config.REPORTS_DIR / "kpi_report.md").write_text(kpi_markdown(results), encoding="utf-8")
    print(f"Wrote {len(results)} metrics to reports/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

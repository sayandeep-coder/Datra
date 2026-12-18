"""Offline statistical analysis of the processed data -> reports/statistical_analysis.md (+ .json).  python -m scripts.run_statistics"""
import json

import pandas as pd

from analytics import config
from analytics.stats_analysis import analyze, knowledge_markdown, report_markdown
from scripts.run_metrics import load_processed


def main() -> int:
    acc = load_processed()
    if "orders" not in acc:
        print("No processed data. Run: python -m scripts.clean_data")
        return 1
    wpath = config.SUPPLEMENTARY_DIR / "weather_history.csv"
    weather = pd.read_csv(wpath) if wpath.is_file() else None
    res = analyze(acc, weather)
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (config.REPORTS_DIR / "statistical_analysis.md").write_text(report_markdown(res), encoding="utf-8")
    (config.REPORTS_DIR / "statistical_analysis.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    (config.ROOT / "knowledge" / "report_statistical_findings.md").write_text(knowledge_markdown(res), encoding="utf-8")
    meaningful = [t for t in res["tests"] if t["meaningful"]]
    print(f"{res['family_size']} tests; meaningful relationships: {len(meaningful)}")
    for t in sorted(res["tests"], key=lambda t: -t["effect"])[:12]:
        print(f"  {t['effect']:.3f} {t['strength']:<10} {'*' if t['meaningful'] else ' '} {t['test']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

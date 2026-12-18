"""Offline pipeline: discover -> read -> profile -> clean -> write outputs.

Touches only local files. No .env, no database, no network.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from . import config
from .cleaning import clean_all
from .config import SPEC_BY_NAME, SPECS
from .ingestion import discover_inputs, profile_all, profile_markdown, read_raw
from .validation import integrity_checks, quality_report_markdown


def _format_for_csv(spec, df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    kinds = {spec.rename.get(c, c): k for c, k in spec.columns.items()}
    kinds.update(spec.derived)
    for name, kind in kinds.items():
        if name not in out.columns:
            continue
        family = kind.partition(":")[0]
        if family in ("date", "ts"):  # always ISO in processed output, whatever the source format was
            out[name] = out[name].dt.strftime(config.DATE_FMT if family == "date" else config.TS_FMT)
    return out


def write_outputs(accepted: dict, rejects: dict, manifest: dict,
                  processed_dir: Path, rejects_dir: Path) -> None:
    processed_dir.mkdir(parents=True, exist_ok=True)
    rejects_dir.mkdir(parents=True, exist_ok=True)
    for name, df in accepted.items():
        spec = SPEC_BY_NAME[name]
        _format_for_csv(spec, df).to_csv(processed_dir / f"{name}.csv", index=False)
        rej = rejects[name]
        _format_for_csv(spec, rej).to_csv(rejects_dir / f"{name}_rejected.csv", index=False)
    (processed_dir / "_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def run_profile(reports_dir: Path | None = None) -> list:
    reports_dir = reports_dir or config.REPORTS_DIR
    reports_dir.mkdir(parents=True, exist_ok=True)
    profiles = profile_all(discover_inputs())
    (reports_dir / "data_profile.md").write_text(profile_markdown(profiles), encoding="utf-8")
    return profiles


def run_clean(processed_dir: Path | None = None, rejects_dir: Path | None = None,
              reports_dir: Path | None = None) -> dict:
    processed_dir = processed_dir or config.PROCESSED_DIR
    rejects_dir = rejects_dir or config.REJECTS_DIR
    reports_dir = reports_dir or config.REPORTS_DIR
    reports_dir.mkdir(parents=True, exist_ok=True)

    inputs = discover_inputs()
    raw = {name: read_raw(p) for name, p in inputs.items() if p is not None}
    missing = [s.csv for s in SPECS if s.name not in raw]
    profiles = profile_all(inputs)
    accepted, rejects, manifest = clean_all(raw)
    write_outputs(accepted, rejects, manifest, processed_dir, rejects_dir)

    report = quality_report_markdown(profiles, integrity_checks(raw), manifest)
    if missing:
        report += "\n## Missing input files\n\n" + "\n".join(f"- `{m}`" for m in missing) + "\n"
    (reports_dir / "data_quality_report.md").write_text(report, encoding="utf-8")
    (reports_dir / "data_profile.md").write_text(profile_markdown(profiles), encoding="utf-8")
    return manifest

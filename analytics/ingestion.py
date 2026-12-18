"""Input discovery, raw reading and profiling. Logs counts/categories only."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

from . import config
from .config import TableSpec


class InputConflictError(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def discover_inputs(specs=None, data_dir: Path | None = None, raw_dir: Path | None = None) -> dict:
    """Return {table_name: Path | None}. Looks only in data/ and data/raw/.

    A file present in both places with different content is a conflict.
    """
    specs = specs or config.SPECS
    data_dir = data_dir or config.DATA_DIR
    raw_dir = raw_dir if raw_dir is not None else data_dir / "raw"
    found = {}
    for spec in specs:
        candidates = [p for p in (data_dir / spec.csv, raw_dir / spec.csv) if p.is_file()]
        if len(candidates) == 2 and _sha256(candidates[0]) != _sha256(candidates[1]):
            raise InputConflictError(f"Conflicting duplicate inputs for {spec.csv} (data/ vs data/raw/)")
        found[spec.name] = candidates[0] if candidates else None
    return found


def read_raw(path: Path) -> pd.DataFrame:
    """Read every column as text; only empty fields are missing values."""
    return pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""], encoding="utf-8-sig")


def _kind_family(kind: str) -> str:
    return kind.split(":")[0]


def profile_table(spec: TableSpec, raw: pd.DataFrame) -> dict:
    """Shape, nulls, duplicates, key uniqueness, ranges. No raw values for text columns."""
    from .cleaning import parse_column  # local import to avoid a cycle

    prof = {
        "table": spec.name,
        "rows": int(len(raw)),
        "columns": int(raw.shape[1]),
        "missing_columns": [c for c in spec.columns if c not in raw.columns],
        "full_row_duplicates": int(raw.duplicated().sum()),
        "key_duplicates": None,
        "cols": {},
    }
    if spec.key and not prof["missing_columns"]:
        prof["key_duplicates"] = int(raw.duplicated(list(spec.key)).sum())
    for col, kind in spec.columns.items():
        if col not in raw.columns:
            continue
        s = raw[col]
        info = {"kind": _kind_family(kind), "nulls": int(s.isna().sum()), "distinct": int(s.nunique())}
        if col not in spec.drop and _kind_family(kind) in ("int", "id", "num", "date", "ts"):
            parsed, bad = parse_column(s, kind)
            info["unparseable"] = int(bad.sum())
            if parsed.notna().any():
                info["min"], info["max"] = str(parsed.min()), str(parsed.max())
        prof["cols"][col] = info
    return prof


def profile_all(inputs: dict) -> list:
    out = []
    for spec in config.SPECS:
        path = inputs.get(spec.name)
        if path is None:
            out.append({"table": spec.name, "rows": None, "missing_file": spec.csv})
            continue
        out.append(profile_table(spec, read_raw(path)))
    return out


def profile_markdown(profiles: list) -> str:
    lines = ["# Data profile", "", "Counts, ranges and categories only. Synthetic dataset, not verified company records.", ""]
    for p in profiles:
        lines.append(f"## {p['table']}")
        if p.get("rows") is None:
            lines += [f"- **Missing input file:** `{p['missing_file']}`", ""]
            continue
        lines.append(f"- rows: {p['rows']:,}; columns: {p['columns']}")
        if p["missing_columns"]:
            lines.append(f"- **missing columns:** {', '.join(p['missing_columns'])}")
        lines.append(f"- full-row duplicates: {p['full_row_duplicates']}; key duplicates: {p['key_duplicates']}")
        lines += ["", "| column | kind | nulls | distinct | unparseable | min | max |", "|---|---|---|---|---|---|---|"]
        for c, i in p["cols"].items():
            lines.append(
                f"| {c} | {i['kind']} | {i['nulls']} | {i['distinct']} | {i.get('unparseable', '')} "
                f"| {i.get('min', '')} | {i.get('max', '')} |"
            )
        lines.append("")
    return "\n".join(lines)

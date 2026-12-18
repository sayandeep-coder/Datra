"""Deterministic analytics and visual selection. All numbers come from SQL results.

Produces metrics, bounded tables and typed chart specs; the LLM never supplies values.
"""
from __future__ import annotations

import math
import re
from datetime import date

import numpy as np

from .schemas import Axis, ChartSpec, Metric, Series, TableData
from .sql_executor import QueryResult
from .templates import Template

_TIME_COL = re.compile(r"(_month|_day|_date|^date|^day|^month)$")
_ID_COL = re.compile(r"(^|_)(id)$")


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and not (isinstance(v, float) and math.isnan(v))


def _col_kinds(result: QueryResult) -> dict:
    kinds = {}
    for i, name in enumerate(result.columns):
        vals = [r[i] for r in result.rows if r[i] is not None]
        if not vals:
            kinds[name] = "empty"
        elif _TIME_COL.search(name) and all(isinstance(v, str) for v in vals):
            kinds[name] = "time"
        elif all(_is_num(v) for v in vals):
            kinds[name] = "numeric"
        else:
            kinds[name] = "category"
    return kinds


def _float(v):
    return None if v is None else float(v)


def describe_series(values: list) -> dict:
    vals = [float(v) for v in values if _is_num(v)]
    if not vals:
        return {}
    out = {"min": min(vals), "max": max(vals), "mean": float(np.mean(vals)), "n": len(vals)}
    if len(vals) > 1:
        out["std"] = float(np.std(vals, ddof=1))
        first, last = vals[0], vals[-1]
        out["first"], out["last"] = first, last
        out["pct_change_first_to_last"] = None if first == 0 else (last - first) / abs(first) * 100.0
    return out


def percent_change(old, new):
    """None when the baseline is zero/missing (no division by zero)."""
    if old in (None, 0) or new is None:
        return None
    return (float(new) - float(old)) / abs(float(old)) * 100.0


def build_outputs(result: QueryResult, template: Template | None, title: str, max_rows: int = 200):
    """Return (metrics, tables, charts, facts). `facts` is what the model/verifier may cite."""
    units = dict(template.units) if template else {}
    kinds = _col_kinds(result)
    num_cols = [c for c, k in kinds.items() if k == "numeric" and not _ID_COL.search(c)]
    metrics, charts = [], []
    tables = []
    facts = {"columns": result.columns, "row_count": len(result.rows), "truncated": result.truncated, "values": []}

    if result.rows:
        tables.append(TableData(title=title, columns=list(result.columns), rows=[list(r) for r in result.rows[:max_rows]],
                                total_rows=len(result.rows), truncated=result.truncated))
        for r in result.rows[:max_rows]:
            facts["values"].extend(v for v in r if _is_num(v))

    hint = (template.chart if template else {}) or {}
    if len(result.rows) == 1 and num_cols:
        for c in num_cols:
            metrics.append(Metric(name=c, value=_float(result.rows[0][result.columns.index(c)]), unit=units.get(c)))
        first = metrics[0]
        charts.append(ChartSpec(kind="kpi", title=title, unit=first.unit, labels=[first.name],
                                series=[Series(name=first.name, values=[first.value])]))
        return metrics, tables, charts, facts

    if len(result.rows) < 2 or not num_cols:
        return metrics, tables, charts, facts

    time_cols = [c for c, k in kinds.items() if k == "time"]
    cat_cols = [c for c, k in kinds.items() if k == "category"]
    idx = {c: i for i, c in enumerate(result.columns)}
    ycol = hint.get("y") if hint.get("y") in num_cols else num_cols[0]
    series_col = hint.get("series") if hint.get("series") in cat_cols else (cat_cols[0] if time_cols and cat_cols else None)
    xcol = hint.get("x") if hint.get("x") in idx else (time_cols[0] if time_cols else (cat_cols[0] if cat_cols else None))

    if xcol and kinds.get(xcol) in ("time", "category", "numeric"):
        xkind = "time" if kinds[xcol] == "time" else ("numeric" if kinds[xcol] == "numeric" else "category")
        want = hint.get("kind") or ("line" if xkind == "time" else "bar")
        if xkind == "time":
            want = "line"
        labels = []
        for r in result.rows:
            lab = str(r[idx[xcol]])
            if lab not in labels:
                labels.append(lab)
        if series_col and series_col != xcol:
            groups = {}
            for r in result.rows:
                groups.setdefault(str(r[idx[series_col]]), {})[str(r[idx[xcol]])] = _float(r[idx[ycol]])
            series = [Series(name=g, values=[m.get(lab) for lab in labels]) for g, m in sorted(groups.items())]
        else:
            by = {str(r[idx[xcol]]): _float(r[idx[ycol]]) for r in result.rows}
            series = [Series(name=ycol, values=[by.get(lab) for lab in labels])]
        if len(labels) <= 60 and len(series) <= 12:
            charts.append(ChartSpec(
                kind="line" if want == "line" else "bar", title=title,
                x=Axis(label=xcol, type=xkind), y=Axis(label=ycol, unit=units.get(ycol), type="numeric"),
                labels=labels, series=series, unit=units.get(ycol)))
            for s in series:
                stats = describe_series(s.values)
                if "pct_change_first_to_last" in stats and stats["pct_change_first_to_last"] is not None:
                    metrics.append(Metric(name=f"{s.name}: change first to last point (%)", value=round(stats["pct_change_first_to_last"], 2), unit="%"))
                if "mean" in stats:
                    metrics.append(Metric(name=f"{s.name}: mean", value=round(stats["mean"], 4), unit=units.get(ycol)))
                for k in ("min", "max"):
                    if k in stats:
                        facts["values"].append(stats[k])
                for k in ("pct_change_first_to_last", "mean"):
                    if stats.get(k) is not None:
                        facts["values"].append(round(stats[k], 2))
    elif len(num_cols) >= 2 and len(result.rows) >= 10:
        a, b = num_cols[0], num_cols[1]
        charts.append(ChartSpec(kind="scatter", title=title, x=Axis(label=a, type="numeric"), y=Axis(label=b, type="numeric"),
                                series=[Series(name=a, values=[_float(r[idx[a]]) for r in result.rows]),
                                        Series(name=b, values=[_float(r[idx[b]]) for r in result.rows])],
                                notes="Association only; not evidence of causation."))
    for m in metrics:
        if m.value is not None:
            facts["values"].append(m.value)
    return metrics, tables, charts, facts


def histogram(values: list, bins: int = 10, title: str = "Distribution", unit: str | None = None) -> ChartSpec:
    vals = np.array([float(v) for v in values if _is_num(v)])
    counts, edges = np.histogram(vals, bins=bins)
    return ChartSpec(kind="histogram", title=title, x=Axis(label="value", unit=unit, type="numeric"), y=Axis(label="count", type="numeric"),
                     labels=[f"{e:.4g}" for e in edges], series=[Series(name="count", values=[float(c) for c in counts])], unit=unit)


def is_empty_aggregate(rows: list) -> bool:
    """True for e.g. AVG/COUNT over zero rows: every row has a NULL and all other numbers are zero."""
    if not rows:
        return True
    for r in rows:
        nums = [v for v in r if _is_num(v)]
        if None not in r or any(v != 0 for v in nums):
            return False
    return True

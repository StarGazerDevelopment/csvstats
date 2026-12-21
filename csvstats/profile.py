"""CSV/TSV profiling (stdlib only)."""
from __future__ import annotations

import csv
import datetime
import math
import os
import re

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}([ T]\d{2}:\d{2}(:\d{2})?)?$")


def _parse_float(text):
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    if math.isnan(value) or math.isinf(value):
        return None
    return value


def _parse_int(text):
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


def infer_type(values):
    """Infer a column type from string values. Returns (type, mixed_flag)."""
    non_empty = [v for v in values if v is not None and str(v).strip() != ""]
    if not non_empty:
        return "empty", False
    ints = sum(1 for v in non_empty if _parse_int(str(v).strip()) is not None)
    floats = sum(1 for v in non_empty if _parse_float(str(v).strip()) is not None)
    dates = sum(1 for v in non_empty if DATE_RE.match(str(v).strip()))
    bools = sum(1 for v in non_empty if str(v).strip().lower() in {"true", "false", "yes", "no"})
    n = len(non_empty)
    if ints == n:
        return "int", False
    if floats == n:
        return "float", False
    if dates == n:
        return "date", False
    if bools == n:
        return "bool", False
    looks_numeric = (ints + floats - ints) / n if n else 0
    # mixed if a substantial share look numeric but not all
    mixed = (floats / n) >= 0.5 and floats < n
    return "string", mixed


def quantile(sorted_values, q):
    if not sorted_values:
        raise ValueError("empty sample")
    if not 0.0 <= q <= 1.0:
        raise ValueError("q must be in [0, 1]")
    n = len(sorted_values)
    if n == 1:
        return float(sorted_values[0])
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, n - 1)
    frac = pos - lo
    return sorted_values[lo] * (1 - frac) + sorted_values[hi] * frac


def _mean_std(values):
    n = len(values)
    if n == 0:
        return None, None
    mean = sum(values) / n
    if n == 1:
        return mean, 0.0
    var = sum((v - mean) ** 2 for v in values) / (n - 1)
    return mean, math.sqrt(var)


def _pearson(xs, ys):
    n = len(xs)
    if n < 2:
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    dx = math.sqrt(sum((a - mx) ** 2 for a in xs))
    dy = math.sqrt(sum((b - my) ** 2 for b in ys))
    if dx == 0 or dy == 0:
        return None
    return num / (dx * dy)


def profile_rows(rows, fieldnames, top=5):
    """Profile rows (iterable of dicts) with given fieldnames.

    Returns {"row_count", "columns": [...], "duplicate_rows", "pairwise_corr": [...]}
    """
    columns = list(fieldnames)
    stats = {
        name: {
            "name": name,
            "non_empty": [],
            "empty": 0,
            "seen": set(),
            "whitespace_padded": False,
        }
        for name in columns
    }
    row_count = 0
    seen_rows = set()
    duplicates = 0
    numeric_pairs = {name: [] for name in columns}  # list of (row_idx, value)
    for row in rows:
        row_count += 1
        key = tuple((row.get(name) or "") for name in columns)
        if key in seen_rows:
            duplicates += 1
        else:
            seen_rows.add(key)
        for name in columns:
            raw = row.get(name)
            text = "" if raw is None else str(raw)
            entry = stats[name]
            if text.strip() == "":
                entry["empty"] += 1
                continue
            if text != text.strip():
                entry["whitespace_padded"] = True
            stripped = text.strip()
            entry["non_empty"].append(stripped)
            entry["seen"].add(stripped)
            value = _parse_float(stripped)
            if value is not None:
                numeric_pairs[name].append((row_count - 1, value))

    out_columns = []
    for name in columns:
        entry = stats[name]
        values = entry["non_empty"]
        col_type, mixed = infer_type(values)
        info = {
            "name": name,
            "type": col_type,
            "count": row_count,
            "non_empty": len(values),
            "nulls": entry["empty"],
            "null_rate": round(entry["empty"] / row_count, 4) if row_count else 0.0,
            "unique": len(entry["seen"]),
            "flags": [],
        }
        if v := entry["whitespace_padded"]:
            info["flags"].append("whitespace_padded")
        if len(entry["seen"]) <= 1 and len(values) > 0:
            info["flags"].append("constant")
        if row_count and entry["empty"] / row_count >= 0.5:
            info["flags"].append("high_null")
        if mixed:
            info["flags"].append("mixed_type")
        if col_type in ("int", "float"):
            nums = sorted(float(v) for v in values)
            mean, std = _mean_std(nums)
            info.update({
                "min": nums[0],
                "max": nums[-1],
                "mean": mean,
                "stdev": std,
                "q25": quantile(nums, 0.25),
                "median": quantile(nums, 0.5),
                "q75": quantile(nums, 0.75),
            })
        counts = {}
        for v in values:
            counts[v] = counts.get(v, 0) + 1
        info["top_values"] = [
            {"value": v, "count": c}
            for v, c in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[: max(1, int(top))]
        ]
        out_columns.append(info)

    # pairwise pearson on numeric columns (complete cases)
    numeric_cols = [name for name in columns if out_columns[[c["name"] for c in out_columns].index(name)]["type"] in ("int", "float")]
    corr = []
    for i in range(len(numeric_cols)):
        for j in range(i + 1, len(numeric_cols)):
            a, b = numeric_cols[i], numeric_cols[j]
            ma = dict(numeric_pairs[a])
            mb = dict(numeric_pairs[b])
            common = sorted(set(ma).intersection(mb))
            r = _pearson([ma[k] for k in common], [mb[k] for k in common])
            if r is not None:
                corr.append({"a": a, "b": b, "r": round(r, 4), "n": len(common)})
    corr.sort(key=lambda item: -abs(item["r"]))
    return {
        "row_count": row_count,
        "column_count": len(columns),
        "columns": out_columns,
        "duplicate_rows": duplicates,
        "pairwise_corr": corr,
    }


def _open_csv(path, delimiter):
    if delimiter == "tab":
        delimiter = "\t"
    if delimiter == "comma":
        delimiter = ","
    fh = open(path, "r", encoding="utf-8", errors="replace", newline="")
    return fh, csv.DictReader(fh, delimiter=delimiter)


def profile_path(path, *, delimiter="comma", top=5, sample=None):
    """Profile a CSV/TSV file. `sample` limits rows processed (first N)."""
    if not os.path.isfile(path):
        raise ValueError(f"file not found: {path}")
    fh, reader = _open_csv(path, delimiter)
    with fh:
        if not reader.fieldnames:
            raise ValueError("file has no header row")
        fieldnames = reader.fieldnames
        if sample:
            def limited():
                for i, row in enumerate(reader):
                    if i >= sample:
                        break
                    yield row
            rows = limited()
        else:
            rows = reader
        result = profile_rows(rows, fieldnames, top=top)
    result["path"] = path
    return result


def drop_null_rows(path, out_path, *, delimiter="comma", min_non_null=None, columns=None):
    """Write rows to out_path, dropping rows with any null (or < min_non_null)."""
    fh, reader = _open_csv(path, delimiter)
    with fh:
        fieldnames = list(reader.fieldnames or [])
        check = list(columns) if columns else fieldnames
        kept = dropped = 0
        with open(out_path, "w", encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=fieldnames, delimiter="\t" if delimiter == "tab" else ",")
            writer.writeheader()
            for row in reader:
                present = sum(1 for c in check if (row.get(c) or "").strip() != "")
                threshold = len(check) if min_non_null is None else min_non_null
                if present >= threshold:
                    writer.writerow(row)
                    kept += 1
                else:
                    dropped += 1
    return {"kept": kept, "dropped": dropped, "out": out_path}

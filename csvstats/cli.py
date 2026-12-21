"""CLI for csvstats (stdlib only)."""
from __future__ import annotations

import argparse
import json
import sys

from csvstats.profile import drop_null_rows, profile_path


def build_parser():
    parser = argparse.ArgumentParser(prog="csvstats", description="Zero-dependency CSV/TSV profiler.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("profile", help="Profile a CSV/TSV file")
    p.add_argument("--path", required=True)
    p.add_argument("--delimiter", default="comma", choices=["comma", "tab", ",", "\t"])
    p.add_argument("--top", type=int, default=5)
    p.add_argument("--sample", type=int, default=None)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("corr", help="Show pairwise numeric correlations")
    p.add_argument("--path", required=True)
    p.add_argument("--columns", default=None, help="Comma-separated columns to restrict to")
    p.add_argument("--delimiter", default="comma", choices=["comma", "tab", ",", "\t"])
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("nulls", help="Drop rows with missing values")
    p.add_argument("--path", required=True)
    p.add_argument("--drop-out", required=True)
    p.add_argument("--min-non-null", type=int, default=None)
    p.add_argument("--columns", default=None)
    p.add_argument("--delimiter", default="comma", choices=["comma", "tab", ",", "\t"])
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.command == "profile":
            result = profile_path(args.path, delimiter=args.delimiter, top=args.top, sample=args.sample)
            if args.json:
                print(json.dumps(result, indent=2))
            else:
                print(f"{result['path']}: {result['row_count']} rows x {result['column_count']} cols, "
                      f"{result['duplicate_rows']} duplicate rows")
                for col in result["columns"]:
                    extras = ""
                    if col["type"] in ("int", "float"):
                        extras = f" mean={col['mean']:.4g} median={col['median']:.4g} stdev={col['stdev']:.4g}"
                    flags = ("  [" + ",".join(col["flags"]) + "]") if col["flags"] else ""
                    print(f"  {col['name']}: {col['type']} non_empty={col['non_empty']} nulls={col['nulls']} "
                          f"unique={col['unique']}{extras}{flags}")
                if result["pairwise_corr"]:
                    top = result["pairwise_corr"][0]
                    print(f"  strongest |corr|: {top['a']}~{top['b']} r={top['r']} (n={top['n']})")
            return 0
        if args.command == "corr":
            result = profile_path(args.path, delimiter=args.delimiter)
            pairs = result["pairwise_corr"]
            if args.columns:
                wanted = {c.strip() for c in args.columns.split(",") if c.strip()}
                pairs = [p for p in pairs if p["a"] in wanted and p["b"] in wanted]
            if args.json:
                print(json.dumps(pairs, indent=2))
            else:
                for p in pairs:
                    print(f"{p['a']}\t{p['b']}\tr={p['r']}\tn={p['n']}")
            return 0
        if args.command == "nulls":
            columns = [c.strip() for c in args.columns.split(",")] if args.columns else None
            result = drop_null_rows(args.path, args.drop_out, delimiter=args.delimiter,
                                    min_non_null=args.min_non_null, columns=columns)
            print(f"kept {result['kept']}, dropped {result['dropped']} -> {result['out']}")
            return 0
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 1


if __name__ == "__main__":
    sys.exit(main())

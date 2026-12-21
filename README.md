# csvstats

Zero-dependency **CSV/TSV profiler** (Python 3.8+ stdlib only): per-column
type inference, null/missing counts, numeric quantiles, top values, duplicate
rows, pairwise correlations, and data-quality flags.

Useful for a first look at any dataset before training/eval: catches empty
columns, constant columns, huge missing rates, and unexpected types.

## Usage

```bash
python -m csvstats profile --path data.csv
python -m csvstats profile --path data.csv --json --top 10
python -m csvstats profile --path data.tsv --delimiter tab
python -m csvstats corr --path data.csv --columns x,y,z
python -m csvstats nulls --path data.csv --drop-out clean.csv
```

Output per column: inferred type (`int|float|bool|date|string`), count, nulls,
unique count, min/max (numeric), mean/stdev/quantiles (numeric), top-k values,
and flags such as `constant`, `high_null`, `mixed_type`, `whitespace_padded`.

## Honest scope

- Type inference is heuristic on the first `--sample` rows (default all):
  a column is `float` if any value parses as float, `int` if all parse as int,
  `date` if all match ISO-8601 `YYYY-MM-DD[...]`, else `string`.
- Correlation is Pearson on numeric columns with complete pairs; rows with
  nulls are excluded pairwise.
- Dates are not parsed to timestamps for stats.
- Large files are streamed row-by-row for profiling; `--drop-out` rewrites
  the file and is not atomic.

## Tests

```bash
python -m unittest discover -s tests -v
```

Tests cover type inference, null accounting, quantiles, top values, duplicate
rows, correlation, quality flags, TSV delimiter, and CLI exit codes.

## License

MIT

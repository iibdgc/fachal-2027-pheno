#!/usr/bin/env python3
"""Generate unique values for each column in a TSV file.

Usage:
    python get_unique_values.py <input.tsv> [output_dir]

The script reads a tab‑separated file with a header line (the header you provided
can be used as‑is). For every column it computes the set of distinct values and
writes them to a separate text file named ``<column_name>_unique.txt`` inside the
output directory (default ``unique_values``). If the output directory does not
exist it will be created.

The script prints a short summary to ``stdout`` showing how many unique values
were found for each column.

Dependencies:
    * Python 3.8+
    * Only the standard library is used (no external packages required).
"""

import sys
import os
import csv
from collections import defaultdict

def main(argv: list[str] | None = None) -> int:
    # Default input file name if none supplied
    default_input = "current_curated_master_table_enriched_dedup_flagged.csv"
    if argv is None:
        argv = sys.argv[1:]

    # Determine input path and optional output dir
    if len(argv) == 0:
        input_path = default_input
        out_dir = "unique_values"
    elif len(argv) == 1:
        input_path = argv[0]
        out_dir = "unique_values"
    elif len(argv) == 2:
        input_path = argv[0]
        out_dir = argv[1]
    else:
        print("Usage: python get_unique_values.py [input.csv] [output_dir]", file=sys.stderr)
        return 1

    if not os.path.isfile(input_path):
        print(f"Error: file not found – {input_path}", file=sys.stderr)
        return 1

    os.makedirs(out_dir, exist_ok=True)

    # Use csv module with appropriate delimiter (comma for .csv files)
    with open(input_path, newline="", encoding="utf-8") as fh:
        # Detect delimiter based on file extension; default to comma.
        delimiter = ","
        if input_path.lower().endswith('.tsv'):
            delimiter = "\t"
        reader = csv.DictReader(fh, delimiter=delimiter)
        # Initialise a set for each column.
        uniques: dict[str, set[str]] = {field: set() for field in reader.fieldnames}
        for row in reader:
            for field, value in row.items():
                # Keep empty strings as a distinct value (they represent missing data).
                uniques[field].add(value)

    # Write per‑column unique values and build a summary.
    summary_lines = []
    for field, values in uniques.items():
        out_path = os.path.join(out_dir, f"{field}_unique.txt")
        # Sort values for reproducibility; treat empty string specially to appear first.
        sorted_vals = sorted(values, key=lambda x: (x != "", x))
        with open(out_path, "w", encoding="utf-8") as out_fh:
            for v in sorted_vals:
                out_fh.write(v + "\n")
        summary_lines.append(f"{field}: {len(values)} unique value(s) → {out_path}")

    print("Unique value extraction complete. Summary:\n" + "\n".join(summary_lines))
    return 0

if __name__ == "__main__":
    sys.exit(main())

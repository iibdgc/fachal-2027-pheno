#!/usr/bin/env python3
"""Utility to query the hygiene ID‑map.

The hygiene pipeline writes three representations of the ID‑map under
``hygiene_out/data_product/id_map``:
    - id_map_long.csv   (long format, one row per identifier)
    - id_map.json       (nested per GMID)
    - id_map.parquet    (columnar Parquet, if pyarrow is installed)

This script lets you quickly look up identifiers by GMID (forward lookup),
perform reverse look‑ups (find GMIDs that contain a given identifier value),
filter by identifier type, and get a brief summary of the map.

Usage examples:
    python query_id_map.py GM100-3361
    python query_id_map.py GM100-3361,GM100-3936 --type alias
    python query_id_map.py @ids.txt            # file with one GMID per line
    python query_id_map.py --reverse C828345-852698
    python query_id_map.py --stats
    python query_id_map.py --output matches.csv GM100-3361
"""
import argparse
import json
import pathlib
import sys
from typing import List

import pandas as pd

# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def locate_id_map(root: pathlib.Path, fmt: str | None) -> tuple[str, pathlib.Path]:
    """Return the format and path of the first existing ID‑map file.

    Preference order (if fmt is None): parquet > json > csv.
    """
    candidates = {
        "parquet": root / "id_map.parquet",
        "json": root / "id_map.json",
        "csv": root / "id_map_long.csv",
    }
    if fmt:
        p = candidates.get(fmt)
        if not p or not p.is_file():
            raise FileNotFoundError(f"Requested format '{fmt}' not found in {root}")
        return fmt, p
    for f, p in candidates.items():
        if p.is_file():
            return f, p
    raise FileNotFoundError(f"No ID‑map file found in {root}")


def read_id_map(fmt: str, path: pathlib.Path) -> pd.DataFrame:
    """Load the ID‑map into a long‑format DataFrame with columns:
        GMID, id_type, id_value
    """
    if fmt == "parquet":
        # pandas will raise a clear error if pyarrow is missing
        return pd.read_parquet(path)
    if fmt == "json":
        raw = json.loads(path.read_text(encoding="utf-8"))
        rows = []
        for rec in raw:
            gm = rec.get("GMID")
            ids = rec.get("identifiers", {})
            for id_type, values in ids.items():
                for v in values:
                    rows.append({"GMID": gm, "id_type": id_type, "id_value": v})
        return pd.DataFrame(rows)
    # csv (long) – already in the desired shape
    return pd.read_csv(path, dtype=str)


def parse_query_argument(arg: str) -> List[str]:
    """Parse the positional query argument.

    * ``@file`` – read one GMID per line from *file*.
    * comma‑separated list – split on commas.
    * single GMID – return a list with that GMID.
    """
    if arg.startswith("@"):
        file_path = pathlib.Path(arg[1:])
        if not file_path.is_file():
            raise FileNotFoundError(f"Query file {file_path} not found")
        return [line.strip() for line in file_path.read_text().splitlines() if line.strip()]
    # split on commas, but also allow a single token without commas
    return [item.strip() for item in arg.split(",") if item.strip()]


def output_results(df: pd.DataFrame, output_path: pathlib.Path | None) -> None:
    """Write or pretty‑print *df*.

    If *output_path* ends with ``.csv`` we write CSV, otherwise JSON.
    If *output_path* is ``None`` we pretty‑print to stdout using ``tabulate``
    (fallback to plain text if the library is unavailable).
    """
    if output_path:
        if output_path.suffix.lower() == ".csv":
            df.to_csv(output_path, index=False)
        else:
            output_path.write_text(df.to_json(orient="records", indent=2), encoding="utf-8")
        print(f"Wrote {len(df)} rows to {output_path}")
    else:
        # pretty table on stdout – use tabulate if available
        try:
            from tabulate import tabulate
            print(tabulate(df, headers="keys", tablefmt="psql", showindex=False))
        except Exception:
            # fallback – simple DataFrame string representation
            print(df.to_string(index=False))

# ---------------------------------------------------------------------------
# Main CLI handling
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Query the hygiene ID‑map (CSV/JSON/Parquet).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "id_source",
        nargs="?",
        default="hygiene_out/data_product/id_map",
        help="Directory containing the ID‑map files.",
    )
    parser.add_argument(
        "query",
        nargs="?",
        default=None,
        help="GMID(s) to look up (comma‑separated) or @FILE with one per line. "
        "Ignored for --reverse or --stats.",
    )
    parser.add_argument(
        "--format",
        choices=["csv", "json", "parquet"],
        help="Force a specific source format (default auto‑detect).",
    )
    parser.add_argument(
        "--type",
        dest="id_type",
        help="Restrict results to a particular identifier column (e.g. alias, well_barcode).",
    )
    parser.add_argument(
        "--reverse",
        action="store_true",
        help="Reverse lookup: given an identifier value, return matching GMID(s).",
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="Print a short summary of the ID‑map instead of row data.",
    )
    parser.add_argument(
        "--output",
        type=pathlib.Path,
        help="Write results to a file (CSV if extension .csv, otherwise JSON).",
    )

    args = parser.parse_args()

    # Load the map
    fmt, map_path = locate_id_map(pathlib.Path(args.id_source), args.format)
    df = read_id_map(fmt, map_path)

    # --stats mode
    if args.stats:
        total_rows = len(df)
        unique_gmids = df["GMID"].nunique()
        unique_ids = df["id_value"].nunique()
        print("--- ID‑map statistics ---")
        print(f"Total rows      : {total_rows}")
        print(f"Unique GMIDs    : {unique_gmids}")
        print(f"Unique id values: {unique_ids}")
        print("Rows per identifier type (top 10):")
        print(df["id_type"].value_counts().head(10).to_string())
        sys.exit(0)

    # Reverse lookup
    if args.reverse:
        if not args.query:
            parser.error("--reverse requires at least one identifier value as <query>.")
        # Support single, comma‑separated, or @file list of identifiers
        identifiers = parse_query_argument(args.query)
        # Filter rows where id_value matches any of the identifiers
        result_df = df[df["id_value"].isin(identifiers)][["GMID", "id_type", "id_value"]].drop_duplicates()
    else:
        if not args.query:
            parser.error("A query (GMID) is required unless --stats or --reverse is used.")
        gmids = parse_query_argument(args.query)
        mask = df["GMID"].isin(gmids)
        result_df = df[mask]
        if args.id_type:
            result_df = result_df[result_df["id_type"] == args.id_type]
        # keep columns tidy
        result_df = result_df[["GMID", "id_type", "id_value"]]

    # Output handling
    output_results(result_df, args.output)


if __name__ == "__main__":
    main()

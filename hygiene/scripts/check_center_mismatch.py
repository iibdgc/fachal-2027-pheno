'''Check mismatches between center_id and Cedars sample IDs.

This script reads `current_curated_master_table_enriched_dedup_flagged.csv` and reports rows where:
  1. `center_id` does not match `Cedars_orig_sample_id`
  2. `center_id` does not match `Cedars_center_sample_id`

It prints two separate tables to stdout and optionally writes them to CSV files.
''' 

import argparse
import pandas as pd
import sys

def main(csv_path: str, out_prefix: str = None, skip_empty: bool = False):
    # Load CSV; assume first row is header
    df = pd.read_csv(csv_path, dtype=str)  # read all columns as strings to avoid type issues
    # Ensure required columns exist
    required = ["center_id", "Cedars_orig_sample_id", "Cedars_center_sample_id"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        sys.stderr.write(f"Error: missing columns in {csv_path}: {missing}\n")
        sys.exit(1)

    # Comparison: treat NaN/empty as mismatch unless --skip-empty is set
    # Use fillna('') for safe string comparison
    df_filled = df[required].fillna('')
    if skip_empty:
        # Exclude rows where either side is blank for each comparison
        mask_orig = (df_filled["center_id"] != "") & (df_filled["Cedars_orig_sample_id"] != "")
        mask_center = (df_filled["center_id"] != "") & (df_filled["Cedars_center_sample_id"] != "")
        df_orig = df_filled[mask_orig]
        df_center = df_filled[mask_center]
    else:
        df_orig = df_filled
        df_center = df_filled
    mismatch_orig = df_orig[df_orig["center_id"] != df_orig["Cedars_orig_sample_id"]]
    mismatch_center = df_center[df_center["center_id"] != df_center["Cedars_center_sample_id"]]

    # Report
    print("=== Mismatches: center_id vs Cedars_orig_sample_id ===")
    if mismatch_orig.empty:
        print("(none)")
    else:
        print(mismatch_orig.to_string(index=False))
        if out_prefix:
            out_path = f"{out_prefix}_orig_mismatch.csv"
            mismatch_orig.to_csv(out_path, index=False)
            print(f"\nWritten to {out_path}")

    print("\n=== Mismatches: center_id vs Cedars_center_sample_id ===")
    if mismatch_center.empty:
        print("(none)")
    else:
        print(mismatch_center.to_string(index=False))
        if out_prefix:
            out_path = f"{out_prefix}_center_mismatch.csv"
            mismatch_center.to_csv(out_path, index=False)
            print(f"\nWritten to {out_path}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Find mismatches between center_id and Cedars sample IDs.")
    parser.add_argument(
        "--csv",
        default="current_curated_master_table_enriched_dedup_flagged.csv",
        help="Path to the enriched master CSV (relative to script location).",
    )
    parser.add_argument(
        "--out-prefix",
        default=None,
        help="If provided, write mismatches to '<out-prefix>_orig_mismatch.csv' and '<out-prefix>_center_mismatch.csv'.",
    )
    parser.add_argument(
        "--skip-empty",
        action="store_true",
        default=False,
        help="If set, rows where either side of the comparison is blank are ignored.",
    )
    args = parser.parse_args()
    # Resolve path relative to script's directory
    import pathlib
    script_dir = pathlib.Path(__file__).parent
    csv_path = (script_dir / args.csv).resolve()
    main(str(csv_path), args.out_prefix, args.skip_empty)

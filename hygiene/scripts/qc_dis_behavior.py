#!/usr/bin/env python3
"""QC script for dis_behavior consistency.

This script validates the relationship between the tokenised ``dis_behavior``
field and the derived location columns in the cleaned master table. It reads
``cleaned_master_table.csv`` from the hygiene output directory and produces a
CSV log of rows that violate any of the defined rules.

Rules enforced:

* ``p-``  → ``dis_loc_perianal`` must be ``0``
* ``p+``  → ``dis_loc_perianal`` must be ``1``
* ``p``   (plain ``p`` without sign) → ``dis_loc_perianal`` must be ``1``
* ``L1``  → ``dis_loc_ileal`` must be ``1``
* ``L2``  → ``dis_loc_colorectal`` must be ``1``
* ``L3``  → ``dis_loc_colorectal`` **and** ``dis_loc_ileal`` must be ``1``
* ``L4``  → ``dis_loc_gi`` **or** ``dis_loc_jejunal`` must be ``1``

The output file ``dis_behavior_qc_violations.csv`` is written to the same
directory as the input CSV (``hygiene_out/review``). Each record contains the
row index (0‑based), the primary identifier ``GMID`` (if present), the original
``dis_behavior`` string, and a semicolon‑separated list of violated rules.
"""

import csv
import pathlib
import sys
from typing import List

# Path to the cleaned master table – adjust if the script is moved.
BASE_DIR = pathlib.Path(__file__).resolve().parents[0] / "hygiene_out" / "review"
INPUT_CSV = BASE_DIR / "cleaned_master_table.csv"
OUTPUT_CSV = BASE_DIR / "dis_behavior_qc_violations.csv"

# Helper to normalise tokens for case‑insensitive comparison.
def token_present(tokens: List[str], target: str) -> bool:
    return any(tok.lower() == target.lower() for tok in tokens)

def main() -> int:
    if not INPUT_CSV.is_file():
        sys.stderr.write(f"Error: {INPUT_CSV} not found.\n")
        return 1

    violations = []
    with INPUT_CSV.open(newline="") as f:
        reader = csv.DictReader(f)
        for idx, row in enumerate(reader):
            db = row.get("dis_behavior", "")
            if not db:
                continue  # nothing to check
            tokens = db.split()
            # Collect any rule breaches for this row.
            row_violations = []

            # p‑ related checks – note that "p" may appear as "p+" or "p-"; we treat them separately.
            if token_present(tokens, "p-"):
                if row.get("dis_loc_perianal") != "0":
                    row_violations.append("p- present but dis_loc_perianal != 0")
            if token_present(tokens, "p+"):
                if row.get("dis_loc_perianal") != "1":
                    row_violations.append("p+ present but dis_loc_perianal != 1")
            # plain "p" (no sign) – after cleaning a bare "p" is always stored as "p+" by the hook,
            # but we keep the rule for completeness.
            if token_present(tokens, "p") and not (token_present(tokens, "p+") or token_present(tokens, "p-")):
                if row.get("dis_loc_perianal") != "1":
                    row_violations.append("p present but dis_loc_perianal != 1")

            # L‑value checks
            if token_present(tokens, "L1"):
                if row.get("dis_loc_ileal") != "1":
                    row_violations.append("L1 present but dis_loc_ileal != 1")
            if token_present(tokens, "L2"):
                if row.get("dis_loc_colorectal") != "1":
                    row_violations.append("L2 present but dis_loc_colorectal != 1")
            if token_present(tokens, "L3"):
                if row.get("dis_loc_colorectal") != "1" or row.get("dis_loc_ileal") != "1":
                    row_violations.append("L3 present but dis_loc_colorectal != 1 or dis_loc_ileal != 1")
            if token_present(tokens, "L4"):
                gi = row.get("dis_loc_gi") == "1"
                jej = row.get("dis_loc_jejunal") == "1"
                if not (gi or jej):
                    row_violations.append("L4 present but neither dis_loc_gi nor dis_loc_jejunal == 1")

            if row_violations:
                violations.append(
                    {
                        "row_index": idx,
                        "GMID": row.get("GMID", ""),
                        "dis_behavior": db,
                        "violations": "; ".join(row_violations),
                    }
                )

    # Write out the log file.
    with OUTPUT_CSV.open("w", newline="") as f:
        fieldnames = ["row_index", "GMID", "dis_behavior", "violations"]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(violations)

    print(f"QC complete. {len(violations)} records with violations written to {OUTPUT_CSV}")
    return 0

if __name__ == "__main__":
    sys.exit(main())

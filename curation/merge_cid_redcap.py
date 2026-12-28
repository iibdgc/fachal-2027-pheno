import os

import pandas as pd

# --- Configuration ---
SOT_FILE = "current_curated_master_table_enriched_dedup_flagged.csv"

# Directory where the RedCap query CSVs are stored after syncing from S3
REDCAP_DIR = os.path.join(os.getcwd(), "pheno_source_fragments", "redcap")

QUERY_FILES = [
    "ChoLabRecruitmentAnd_DATA_2026-03-24_2148.csv",
    "IBDGCParticipantRegi_DATA_2026-03-24_2152.csv",
    "IlealPostOperativeSt_DATA_2026-03-24_2156.csv",
    "MechanismsOfMicrobio_DATA_2026-03-24_2155.csv",
]

# OR match: query consortium_id is checked against any of these SOT columns
SOT_ID_COLS = ["niddk_cid", "center_id", "center_alt_id"]
QUERY_ID_COL = "consortium_id"
SOT_OUTSTANDING_COL = "outstanding"
SOT_DEPRECATE_COL = "deprecate"

OUTPUT_DIR = "merge_outputs"
os.makedirs(OUTPUT_DIR, exist_ok=True)

# --- Load and filter Source of Truth (single read) ---
print("Loading source of truth...")

sot_cols_needed = SOT_ID_COLS + [SOT_OUTSTANDING_COL, SOT_DEPRECATE_COL]
sot = pd.read_csv(SOT_FILE, dtype=str, usecols=sot_cols_needed)

# Only strip/normalize filter columns — keep NaN as NaN in ID columns
sot[SOT_OUTSTANDING_COL] = sot[SOT_OUTSTANDING_COL].str.strip()
sot[SOT_DEPRECATE_COL] = sot[SOT_DEPRECATE_COL].fillna("").str.strip()

# Strip whitespace from ID columns but preserve NaN
for col in SOT_ID_COLS:
    sot[col] = sot[col].str.strip()  # str.strip() on NaN stays NaN safely

sot_filtered = sot[
    (sot[SOT_OUTSTANDING_COL].str.upper() == "TRUE")
    & (sot[SOT_DEPRECATE_COL].str.upper() != "TRUE")
].copy()

del sot  # free full table

print(f"  SOT total records        : {len(sot_filtered):,} (post-filter)")

# Build unified valid ID set — NaN values are naturally excluded by dropna()
valid_ids = set()
for col in SOT_ID_COLS:
    ids = set(sot_filtered[col].dropna().unique())
    print(f"  Unique IDs in '{col}' : {len(ids):,}")
    valid_ids.update(ids)

print(f"  Combined unique valid IDs: {len(valid_ids):,}\n")

# --- Process each query file ---
all_matched_ids = set()

for query_file in QUERY_FILES:
    # Build full path to the RedCap CSV inside the synced directory
    query_path = os.path.join(REDCAP_DIR, query_file)
    print(f"Processing: {query_path}")

    query_df = pd.read_csv(query_path, dtype=str)

    if QUERY_ID_COL not in query_df.columns:
        print(
            f"  [WARNING] '{QUERY_ID_COL}' column not found in {query_file}. Skipping.\n"
        )
        continue

    query_df[QUERY_ID_COL] = query_df[QUERY_ID_COL].str.strip()

    # OR match: consortium_id hits any of the three SOT ID columns
    matched_ids = valid_ids.intersection(set(query_df[QUERY_ID_COL].dropna()))
    matched_df = query_df[query_df[QUERY_ID_COL].isin(matched_ids)].copy()

    all_matched_ids.update(matched_ids)

    total_query_ids = query_df[QUERY_ID_COL].nunique()
    matched_count = len(matched_ids)
    unmatched_count = total_query_ids - matched_count

    print(f"  Query records           : {len(query_df):,}")
    print(f"  Unique consortium IDs   : {total_query_ids:,}")
    print(f"  Matched to SOT     : {matched_count:,}")
    print(f"  Unmatched               : {unmatched_count:,}")
    print(f"  Matched result rows     : {len(matched_df):,}")

    base_name = os.path.splitext(query_file)[0]
    output_file = os.path.join(OUTPUT_DIR, f"{base_name}_matched.csv")
    matched_df.to_csv(output_file, index=False)
    print(f"  Output saved to         : {output_file}\n")

# --- Cross-query SOT summary ---
print("=" * 60)
print("Cross-query SOT match summary")
print("=" * 60)

sot_match_mask = (
    sot_filtered["niddk_cid"].isin(all_matched_ids)
    | sot_filtered["center_id"].isin(all_matched_ids)
    | sot_filtered["center_alt_id"].isin(all_matched_ids)
)
sot_matched_summary = sot_filtered[sot_match_mask].copy()

print(
    f"  Total unique consortium IDs matched across all queries : {len(all_matched_ids):,}"
)
print(
    f"  SOT filtered records                                   : {len(sot_filtered):,}"
)
print(
    f"  SOT records matched by any query (OR across ID cols)   : {len(sot_matched_summary):,}"
)
print(
    f"  SOT records unmatched by any query                     : {len(sot_filtered) - len(sot_matched_summary):,}"
)

summary_output = os.path.join(OUTPUT_DIR, "sot_cross_query_matched_summary.csv")
sot_matched_summary.to_csv(summary_output, index=False)
print(f"\n  Summary saved to: {summary_output}")
print("Done.")

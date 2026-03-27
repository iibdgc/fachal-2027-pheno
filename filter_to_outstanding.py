import numpy as np
import pandas as pd

# Load data
df = pd.read_csv("current_curated_master_table_enriched.csv", dtype=str)

id_cols = ["niddk_cid", "center_id", "center_alt_id"]


# Normalize: treat blank strings, 'NA', 'nan', 'none' as missing
def normalize_ids(series):
    return series.str.strip().replace(
        to_replace=["", "NA", "nan", "none", "NaN", "None"], value=np.nan, regex=False
    )


for col in id_cols:
    if col in df.columns:
        df[col] = normalize_ids(df[col])

# For each ID column, flag rows where the ID is non-null AND duplicated
dup_flags = pd.DataFrame(index=df.index)

for col in id_cols:
    if col in df.columns:
        # duplicated(keep=False) marks ALL occurrences of a duplicate as True
        is_dup = df[col].notna() & df[col].duplicated(keep=False)
        dup_flags[f"is_dup_{col}"] = is_dup
    else:
        dup_flags[f"is_dup_{col}"] = False

# Combine: True if duplicated on ANY id field
df["is_duplicate"] = dup_flags.any(axis=1)

# Optional: show which ID field(s) triggered the flag
df["duplicate_on"] = dup_flags.apply(
    lambda row: [col.replace("is_dup_", "") for col in dup_flags.columns if row[col]],
    axis=1,
).apply(lambda x: ", ".join(x) if x else "")


# --- Helper: load an ID list file ---
def load_id_set(filepath):
    with open(filepath, "r") as f:
        return set(line.strip() for line in f if line.strip())


# --- Helper: match ID set against GMID only ---
def flag_from_gmid(df, id_set):
    return df["GMID"].apply(lambda val: str(val) in id_set if pd.notna(val) else False)


# --- Helper: match ID set against id_cols ---
def flag_from_id_cols(df, id_cols, id_set):
    return df[id_cols].apply(
        lambda row: any(str(val) in id_set for val in row if pd.notna(val)),
        axis=1,
    )


# --- Add 'share_restricted' column (matches against id_cols) ---
try:
    share_restricted_ids = load_id_set("share_restricted_ids.txt")
    df["share_restricted"] = flag_from_id_cols(df, id_cols, share_restricted_ids)
except FileNotFoundError:
    print(
        "Warning: 'share_restricted_ids.txt' not found. Setting 'share_restricted' to False for all rows."
    )
    df["share_restricted"] = False

# --- Add 'deprecate' column (matches against GMID) ---
try:
    deprecate_ids = load_id_set("deprecate.txt")
    df["deprecate"] = flag_from_gmid(df, deprecate_ids)
except FileNotFoundError:
    print(
        "Warning: 'deprecate.txt' not found. Setting 'deprecate' to False for all rows."
    )
    df["deprecate"] = False

# --- Add 'redcap_linked' column (matches against niddk_cid, center_id, or center_alt_id) ---
try:
    redcap_linked_ids = load_id_set("redcap_linked.txt")
    df["redcap_linked"] = flag_from_id_cols(df, id_cols, redcap_linked_ids)
except FileNotFoundError:
    print(
        "Warning: 'redcap_linked.txt' not found. Setting 'redcap_linked' to False for all rows."
    )
    df["redcap_linked"] = False

# --- Add 'outstanding' column based on specified conditions ---
df["outstanding"] = (
    (df["affection"] != "Unaffected")
    & (df["control"] != "1")
    & (df["diag_yr"].isna() | (df["diag_yr"] == ""))
    & (df["jewish"] != "Yes")
    & (df["dis_location"].isna() | (df["dis_location"] == ""))
    & (df["dis_extent"].isna() | (df["dis_extent"] == ""))
    & (df["is_duplicate"] == False)
    & (df["share_restricted"] == False)
    & (df["deprecate"] == False)
    & (df["redcap_linked"] == False)
)

# Save output
df.to_csv("current_curated_master_table_enriched_dedup_flagged.csv", index=False)

# Summary
print(f"Total records     : {len(df)}")
print(f"Flagged duplicates: {df['is_duplicate'].sum()}")
print(f"Share-restricted  : {df['share_restricted'].sum()}")
print(f"Deprecate         : {df['deprecate'].sum()}")
print(f"REDCap linked     : {df['redcap_linked'].sum()}")
print(f"Outstanding       : {df['outstanding'].sum()}")
print(f"\nBreakdown by ID field:")
for col in id_cols:
    flag_col = f"is_dup_{col}"
    if flag_col in dup_flags.columns:
        print(f"  {col}: {dup_flags[flag_col].sum()} flagged rows")

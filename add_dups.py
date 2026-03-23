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

# --- Add 'share_restricted' column ---
try:
    with open("share_restricted_ids.txt", "r") as file:
        share_restricted_ids = set(line.strip() for line in file)
    df["share_restricted"] = df[id_cols].apply(
        lambda row: any(
            str(val) in share_restricted_ids for val in row if pd.notna(val)
        ),
        axis=1,
    )
except FileNotFoundError:
    print(
        "Warning: 'share_restricted_ids.txt' not found. Setting 'share_restricted' to False for all rows."
    )
    df["share_restricted"] = False

# --- Add 'outstanding' column based on specified conditions ---
df["outstanding"] = (
    (df["affection"] != "Unaffected")
    & (df["control"] != "1")
    & (df["diag_yr"].isna() | (df["diag_yr"] == ""))  # diag_yr is blank
    & (df["jewish"] != "Yes")
    & (df["dis_location"].isna() | (df["dis_location"] == ""))  # dis_location is blank
    & (df["is_duplicate"] == False)
    & (df["share_restricted"] == False)
)

# Save output
df.to_csv("current_curated_master_table_enriched_dedup_flagged.csv", index=False)

# Summary
print(f"Total records     : {len(df)}")
print(f"Flagged duplicates: {df['is_duplicate'].sum()}")
print(f"Share-restricted  : {df['share_restricted'].sum()}")
print(f"Outstanding       : {df['outstanding'].sum()}")
print(f"\nBreakdown by ID field:")
for col in id_cols:
    flag_col = f"is_dup_{col}"
    if flag_col in dup_flags.columns:
        print(f"  {col}: {dup_flags[flag_col].sum()} flagged rows")

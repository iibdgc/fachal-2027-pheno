import pandas as pd

# Load data
df = pd.read_csv("current_curated_master_table_enriched_dedup_flagged.csv")

# Define variables of interest
vars_of_interest = [
    "affection",
    "atnfcyclo_diag",
    "atnfcyclo_ind",
    "diag_age",
    "diag_yr",
    "dis_behavior",
    "dis_loc_colorectal",
    "dis_loc_extensive",
    "dis_loc_gi",
    "dis_loc_ileal",
    "dis_loc_jejunal",
    "dis_loc_left",
    "dis_loc_perianal",
    "dis_loc_proctitis",
    "family_history",
    "family_type",
    "hispanic",
    "immuno_diag",
    "ivster_diag",
    "jewish",
    "joint_as",
    "liver_psc",
    "nocigar_day",
    "operation_ad",
    "oralster_diag",
    "race",
    "race_other",
    "review_yr",
    "sex",
    "smoking",
    "smoking_start",
    "smoking_stop",
    "surgery",
    "surgery_acute",
    "surgery_chronic",
    "surgery_dysplasia",
    "surgery_yr",
    "yob",
]

# Keep only columns that exist in the dataframe
existing_vars = [v for v in vars_of_interest if v in df.columns]
missing_vars = [v for v in vars_of_interest if v not in df.columns]

if missing_vars:
    print(
        f"Warning: The following variables were not found and will be skipped:\n{missing_vars}\n"
    )

# Compute proportion missing per variable, grouped by investigator
summary = (
    df.groupby("investigator")[existing_vars]
    .apply(lambda g: g.isnull().mean())
    .reset_index()
)

# Add overall missingness total row
total_missing_row = df[existing_vars].isnull().mean().to_frame().T
total_missing_row.insert(0, "investigator", "TOTAL MISSING %")
summary = pd.concat([summary, total_missing_row], ignore_index=True)

# Format numeric columns as whole number percentages
for col in existing_vars:
    summary[col] = summary[col].apply(
        lambda x: f"{x * 100:.0f}%" if pd.notnull(x) else "N/A"
    )

# Add total counts present row (non-null counts across entire dataset)
count_row = df[existing_vars].notnull().sum().to_frame().T
count_row.insert(0, "investigator", "TOTAL COUNT PRESENT")
count_row[existing_vars] = count_row[existing_vars].astype(int).astype(str)
summary = pd.concat([summary, count_row], ignore_index=True)

# Display
print(summary.to_string(index=False))

# Export
summary.to_csv("missingness_summary_by_investigator.csv", index=False)
print("\nSummary saved to: missingness_summary_by_investigator.csv")

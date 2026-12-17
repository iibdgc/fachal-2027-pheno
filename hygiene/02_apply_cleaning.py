"""02_apply_cleaning.py - writes the cleaned table, change log, row flags and analysis flags (INTERNAL: has IDs)."""

import json

import pandas as pd
from hygiene.cleaning import clean_table
from hygiene.config import CFG
from hygiene.pipeline import Run, out, write_manifest

CFG.out_dir.mkdir(exist_ok=True)
run = Run.build()
raw, specs, clean, checks = run.raw, run.specs, run.clean, run.checks
rec_id = run.record_id

log = run.log.copy()
log.insert(1, "record_id", log["row"].map(rec_id))
log.insert(2, "source_line", log["row"] + 2)
log.to_csv(out("review", "cleaning_change_log.csv"), index=False)
log[log.action == "quarantine"].to_csv(
    out("review", "cleaning_quarantine.csv"), index=False
)
run.ov_report.to_csv(out("review", "overrides_applied.csv"), index=False)

flag_rows = [
    pd.DataFrame(
        {"row": c["mask"][c["mask"]].index, "check": name, "severity": c["severity"]}
    )
    for name, c in checks.items()
    if c["mask"].any()
]
qc = (
    pd.concat(flag_rows)
    if flag_rows
    else pd.DataFrame(columns=["row", "check", "severity"])
)
qc.insert(1, "record_id", qc["row"].map(rec_id))
qc.insert(2, "source_line", qc["row"] + 2)
qc.to_csv(out("review", "row_qc_flags.csv"), index=False)

af = run.flags.copy()
af.insert(0, "record_id", rec_id)
af.insert(1, "source_line", af.index + 2)
af.to_csv(out("review", "analysis_flags.csv"), index_label="row")

# ---- provenance: map old identifier to new name ----
# Map legacy Cedars identifiers to new standardized names
if "Cedars_mapping_source" in clean.columns:
    clean["mapping_source"] = clean["Cedars_mapping_source"]
    if "Cedars_mapping_source" in specs:
        specs["mapping_source"] = specs["Cedars_mapping_source"]
    clean = clean.drop(columns=["Cedars_mapping_source"])
    specs.pop("Cedars_mapping_source", None)
if "Cedars_orig_sample_id" in clean.columns:
    clean["orig_sample_id"] = clean["Cedars_orig_sample_id"]
    if "Cedars_orig_sample_id" in specs:
        specs["orig_sample_id"] = specs["Cedars_orig_sample_id"]
    clean = clean.drop(columns=["Cedars_orig_sample_id"])
    specs.pop("Cedars_orig_sample_id", None)
if "Cedars_center_sample_id" in clean.columns:
    clean["center_sample_id"] = clean["Cedars_center_sample_id"]
    if "Cedars_center_sample_id" in specs:
        specs["center_sample_id"] = specs["Cedars_center_sample_id"]
    clean = clean.drop(columns=["Cedars_center_sample_id"])
    specs.pop("Cedars_center_sample_id", None)
if "vcf_sample_id" in clean.columns:
    clean["well_barcode"] = clean["vcf_sample_id"]
    # Ensure the new column has the same spec as the legacy one for downstream cleaning steps
    if "vcf_sample_id" in specs:
        specs["well_barcode"] = specs["vcf_sample_id"]
    # Remove the legacy column from further processing (drop from dataframe and specs)
    if "vcf_sample_id" in clean.columns:
        clean = clean.drop(columns=["vcf_sample_id"])
        specs.pop("vcf_sample_id", None)

## Write the phenotype‑only master table (IDs removed)
master_pheno = clean.drop(columns=[
    "alias",
    "well_barcode",

    "niddk_cid",
    "center_id",
    "center_alt_id",
    "subject_id_wes",
    "seq_id_wes",
    "duplicate_on",
    # New Cedars fields (renamed)
    "mapping_source",
    "orig_sample_id",
    "center_sample_id",
], errors="ignore")
master_pheno.to_csv(out("review", "master_pheno_table.csv"), index=False)

## Build a long‑format ID map (one row per identifier value)
# Define columns to include in the ID map. Mapping of source column to identifier type.
# For center identifiers, both center_id and center_alt_id map to the same id_type "center_id".
# New Cedars fields are also included with their renamed versions.
# Duplicate handling fields are added but remain in the master phenotype table.
id_map_columns = [
    ("alias", "alias"),
    ("well_barcode", "well_barcode"),
    ("niddk_cid", "niddk_cid"),
    ("center_id", "center_id"),
    ("center_alt_id", "center_id"),  # merged onto center_id
    ("subject_id_wes", "subject_id_wes"),
    ("seq_id_wes", "seq_id_wes"),
    ("duplicate_on", "duplicate_on"),
    # New Cedars fields (renamed)
    ("mapping_source", "mapping_source"),
    ("orig_sample_id", "orig_sample_id"),
    ("center_sample_id", "center_sample_id"),
    # Duplicate group and flags
    ("duplicate_group_id", "duplicate_group_id"),
    ("is_duplicate", "is_duplicate"),
    ("is_representative", "is_representative"),
]

records = []
for src_col, id_type in id_map_columns:
    if src_col not in clean.columns:
        continue
    series = clean[src_col]
    for idx, val in series.dropna().items():
        # Split on colon delimiters as before
        for token in str(val).split(":"):
            token = token.strip()
            if not token:
                continue
            # For center identifiers, we may get values from both columns; ensure uniqueness per GMID later
            records.append({"GMID": clean.at[idx, "GMID"], "id_type": id_type, "id_value": token})
# After collecting, deduplicate exact duplicate rows (same GMID, id_type, id_value)
if records:
    id_long = pd.DataFrame.from_records(records).drop_duplicates()
else:
    id_long = pd.DataFrame(columns=["GMID", "id_type", "id_value"])


# CSV (long) – note we use the word "long" per request

# Write ID‑map files to the designated product directory
id_maps_dir = CFG.out_dir / "data_product" / "id_map"
id_maps_dir.mkdir(parents=True, exist_ok=True)

id_long.to_csv(id_maps_dir / "id_map_long.csv", index=False)

# JSON – nested per GMID
nested = (
    id_long.groupby("GMID")
    .apply(lambda df: df.groupby("id_type")["id_value"].apply(list).to_dict())
    .to_dict()
)
json_list = [{"GMID": gm, "identifiers": ids} for gm, ids in nested.items()]
with open(id_maps_dir / "id_map.json", "w", encoding="utf-8") as jf:
    json.dump(json_list, jf, indent=2)

# Parquet – columnar representation of the long table (pyarrow engine is available)
id_long.to_parquet(id_maps_dir / "id_map.parquet")

# --------------------------------------------------
# NOTE: Cross‑field consistency adjustments for dis_behavior have been
# omitted from this stage. All trimming and token removal is now handled
# directly in the dis_behavior hook. The cleaning pipeline proceeds
# without the additional cross‑field logic.

_, log2, _ = clean_table(
    clean, specs, run.approved
)  # keep the top import: from hygiene.cleaning import clean_table
residual = log2[log2.action != "flag"]
shift_n = (
    int(checks["suspected_column_shift"]["mask"].sum())
    if "suspected_column_shift" in checks
    else 0
)
summary = {
    "rows": len(raw),
    "cells_changed_by_action": log.action.value_counts().to_dict(),
    "cells_changed_by_rule": log.rule.value_counts().to_dict(),
    "rows_with_qc_flags": int(qc["row"].nunique()),
    "rows_suspected_column_shift": shift_n,
    "default_analysis_rows": int(run.flags.analysis_include.sum()),
    "record_overrides_applied": (
        int((run.ov_report.status == "applied").sum()) if len(run.ov_report) else 0
    ),
    "idempotent": bool(residual.empty),
}
json.dump(summary, open(out("machine", "cleaning_summary.json"), "w"), indent=2, default=str)
write_manifest("02_apply_cleaning", __file__,
               extra=dict(rows=len(raw),
                          default_analysis_rows=int(run.flags.analysis_include.sum()),
                          overrides_applied=int((run.ov_report.status == "applied").sum())
                          if len(run.ov_report) else 0))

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

clean.to_csv(out("review", "cleaned_master_table.csv"), index=False)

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

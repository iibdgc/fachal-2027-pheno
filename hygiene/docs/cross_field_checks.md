# Cross‑field checks and analysis set

The pipeline runs a set of **QC checks** after cleaning each row. Checks are *flagged only* – they are recorded in `row_qc_flags.csv` but never automatically repaired.

| Check | Description |
|-------|-------------|
| Diagnosis age vs. `diag_yr - yob` | Flags rows where the reported diagnosis age differs from the derived age by more than `CFG.diag_age_tol` years. |
| Diagnosis before birth | Flags rows where the diagnosis year is earlier than the year of birth. |
| Surgery year vs. surgery flags & diagnosis year | Ensures consistency between surgery dates and related flags. |
| Diagnosis after review | Detects cases where a diagnosis is recorded after the review date. |
| Smoking start/stop order & start before birth | Validates logical order of smoking‑related dates. |
| `smoking_ever` vs. smoking detail | Checks consistency between ever‑smoker flag and detailed smoking information. |
| Cigarettes for a never‑smoker | Flags non‑zero cigarette counts for participants marked as never smokers. |
| Control vs. case diagnosis or affection | Ensures the `control` field matches the `affection` status. |
| `Unaffected` diagnosis with `Affected` status | Flags contradictory affection labels.

Rows that trigger any of these checks are listed in `row_qc_flags.csv`. A subset of flags (`suspected_column_shift`) influences the **analysis set**:

* A row is included in the analysis set only if all of the following hold (see `checks.funnel_steps()`):
  1. The row has a GMID.
  2. It is **not** flagged as a suspected column shift.
  3. `is_representative` is `True`.
  4. `deprecate` is **not** `True`.
  5. The case/control status is determinable.

Rows failing any of these criteria are omitted from downstream analyses and from the share‑safe data dictionary.

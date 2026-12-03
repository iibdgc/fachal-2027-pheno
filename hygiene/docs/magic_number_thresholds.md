# Magic Number & Threshold Configuration

The hygiene pipeline contains several numeric thresholds that were previously hard‑coded throughout the codebase.  These thresholds control how the **data dictionary**, **diagnostics**, and **cleaned master table** are generated (e.g., when to truncate a list of categorical levels, how many rows are required before an issue is reported, etc.).

## How to change them

All thresholds are now defined in a single CSV file:

```
rules/magic_number_thresholds.csv
```

The file contains three columns:

- **parameter** – the internal name used by the pipeline (matches a field in `hygiene/config.py`).
- **default**   – the value the pipeline will fall back to if the CSV is missing or the entry is malformed.
- **description** – a short human‑readable explanation of what the parameter does.

At runtime `hygiene/config.py` reads this CSV (if it exists) and overwrites the corresponding attributes of the `CFG` dataclass.  No code changes are required after editing the CSV.

## Available parameters

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `max_vocab_levels` | 50 | Maximum number of categorical levels shown before truncating in the data dictionary. |
| `heavy_unknown_threshold` | 5 | Number of unknown‑like binary fields that flags a row as *heavy unknown*. |
| `two_digit_yob_min` | 20 | Lower bound for treating two‑digit year of birth as a 19xx window for expansion. |
| `issue_group_min` | 25 | Minimum number of rows for an issue group to be reported in diagnostics (issue concentration). |
| `suspect_quarantine_min` | 3 | Minimum number of quarantined fields in a row to be flagged as a suspect shifted row. |
| `fill_rate_diff_pct` | 20 | Absolute percent‑difference threshold for reporting fill‑rate differences between GMID‑missing rows and others. |
| `concentration_pct` | 0.5 | Top‑source concentration proportion that switches the description to *concentrated* vs *spread out*. |
| `shift_partial_min` | 1 | Lower bound for partial shift detection (hits ≥ this value). |
| `two_digit_yob_expand_confidence` | 0.90 | Confidence proportion (e.g., 90 %) required to auto‑expand two‑digit YOB to 19xx (currently only used in narrative text). |

## Deprecation notice

The older file `rules/technical_debt_parameters.csv` is retained only for backward compatibility and now contains a comment directing users to the new CSV.

---

*If you add new numeric thresholds to the code, remember to add a row to `magic_number_thresholds.csv` and expose the attribute in `hygiene/config.py`.*
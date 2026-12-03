# Configuration (`hygiene/config.py`)

| Setting | Default | Meaning |
|---|---|---|
| `source_path` | `current_curated_master_table_enriched_dedup_flagged.csv` | Input table (read with every column as text) |
| `out_dir` | `hygiene_out` | Output folder |
| `registry_path` | `rules/field_registry.csv` | Field registry CSV |
| `synonyms_path` | `rules/value_synonyms.csv` | Synonym table CSV |
| `decision_log_path` | `rules/decision_log.csv` | Decision‑log tracking file (generated if missing) |
| `overrides_path` | `rules/record_overrides.csv` | Overrides CSV |
| `share_safe` | `True` | When **True**, counts < `k_share` are shown as `<5` and IDs/names are never printed |
| `k_share` | `5` | Threshold for share‑safe masking |
| `max_vocab_levels` | `50` | Max levels shown before truncating in the data dictionary |
| `heavy_unknown_threshold` | `5` | Number of unknown‑like binary fields that flags a row as *heavy unknown* |
| `two_digit_yob_min` | `20` | Lower bound for treating two‑digit year of birth as a 19xx window |
| `issue_group_min` | `25` | Minimum number of rows for an issue group to be reported in diagnostics |
| `suspect_quarantine_min` | `3` | Minimum number of quarantined fields in a row to be flagged as a suspect shifted row |
| `fill_rate_diff_pct` | `20` | Absolute percent‑difference threshold for reporting fill‑rate differences |
| `concentration_pct` | `0.5` | Top‑source concentration proportion for *concentrated* vs *spread out* description |
| `shift_partial_min` | `1` | Lower bound for partial shift detection (hits ≥ this value) |
| `two_digit_yob_expand_confidence` | `0.90` | Confidence required to auto‑expand two‑digit YOB |
| `year_lo` | `1900` | Plausible lower year bound |
| `age_max` | `110` | Plausible maximum age |
| `count_max` | `200` | Plausible maximum count |
| `serial_lo` | `20000` | Excel date serial lower bound (~1954) |
| `serial_hi` | `60000` | Excel date serial upper bound (~2064) |
| `unknown_policy` | `"null"` | `"null"`: unknown‑like labels become empty; `"level"`: kept as `Unknown` |
| `two_digit_yob_to_19xx` | `False` | Whether to auto‑expand two‑digit YOB to 19xx (decide with diagnostics) |
| `diag_age_tol` | `1` | Years of slack for `diag_age` vs `diag_yr - yob` |
| `control_means_control` | `"1"` | Value that marks a row as a control |
| `shift_min_hits` | `3` | Number of quarantined shift‑signature fields that mark a suspected column shift |
| `exclude_no_gmid` | `False` | If **True**, rows without a GMID are excluded from the analysis set |

These settings are exposed as attributes of the `CFG` dataclass; the pipeline reads the optional `rules/magic_number_thresholds.csv` at runtime to override any of the numeric defaults.

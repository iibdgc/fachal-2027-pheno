# IBD phenotype table hygiene pipeline

Cleans the curated master phenotype table, documents what was changed and why, and produces an analyst-facing briefing. Every rule lives in one of three CSV files. The scripts only read them.

## Quick start

```bash
python run_all.py              # production: 02 -> 03 -> 04 (rules unchanged)
python run_all.py --discover   # 01 + 05 first, then 02 -> 03 -> 04 (new data or a rule change)
```

- `run_all.py` runs each script with the project root as the working directory. It stops at the first failure, including 02's idempotency check.
- If you run a script directly, run it from the project root. `source_path`, `out_dir` and `approved_map_path` are relative to the working directory.
- Requirements: Python 3.10+ (developed on 3.12), `pandas`, `numpy`.

## Layout

```
01_hygiene_report.py          what is wrong with the source, and what the cleaner did
02_apply_cleaning.py          writes the cleaned table, change log, row flags (INTERNAL)
03_build_data_dictionary.py   data dictionary and controlled vocabularies
04_analyst_briefing.py        decisions needed from analysts, with row/cell counts
05_diagnostics.py             evidence for data-owner questions (INTERNAL)
run_all.py                    runs the scripts in order

field_registry.csv            one row per field: type, privacy, flags, sentinels
value_synonyms.csv            label -> canonical label, per field
value_maps_approved.csv       human-approved overrides (your decision record)

hygiene/
  config.py                   all settings (paths, policies, ranges, share-safe mode)
  registry.py                 reads the two registries into FieldSpec objects
  cleaning.py                 rules and per-kind resolvers (the cleaner itself)
  checks.py                   cross-field checks and the analysis-set funnel
  pipeline.py                 Run.build(): raw -> clean -> checks -> flags; manifests
  util.py                     text normalization, count masking, markdown tables
```

Every script calls `Run.build()` and gets the same objects, so the scripts cannot drift apart. Each script re-runs the full cleaning, so a normal run cleans the table three times and `--discover` five. This is correct but slow.

## Where to change things

| You want to... | Edit |
|---|---|
| Add or reclassify a field, mark it deferred or hidden | `field_registry.csv` |
| Add a spelling variant or label merge that is always right | `value_synonyms.csv` |
| Override one specific raw value (including emptying it) | `value_maps_approved.csv` |
| Change a policy, range or share-safe setting | `hygiene/config.py` |
| Change how a kind of field is cleaned | `hygiene/cleaning.py` |
| Add a cross-field check | `hygiene/checks.py` |

After any change, run `python run_all.py --discover`, read the new reports, and then run it again without the flag once the rules are stable.

## Workflow

1. **Discover.** `python run_all.py --discover` writes `value_map_suggestions.csv`, the hygiene report and the diagnostics.
2. **Review** `value_map_suggestions.csv`. Add the mappings you want to `value_maps_approved.csv`. Do not edit the suggestions file in place: it is regenerated on every discover run.
3. **Decide the open settings** (see Settings). `05_diagnostics` section 3 gives the evidence for `two_digit_yob_to_19xx`.
4. **Freeze and produce.** `python run_all.py`.
5. **Record analyst decisions** in `analyst_decisions.csv`. Re-running 04 keeps the recorded outcomes (matched on `id`).

Commit the code, the three CSVs and the baseline output together. The manifests record hashes, so a later diff shows which input changed.

## Configuration (`hygiene/config.py`)

| Setting | Default | Meaning |
|---|---|---|
| `source_path` | `current_curated_master_table_enriched_dedup_flagged.csv` | Input table (read with every column as text) |
| `out_dir` | `hygiene_out` | Output folder |
| `approved_map_path` | `value_maps_approved.csv` | Approved overrides. A missing file is an error. |
| `share_safe` | `True` | Mask counts below `k_share`; never print names or IDs |
| `k_share` | `5` | Masking threshold (shown as `<5`) |
| `unknown_policy` | `"null"` | `"null"`: Unknown-like category labels become empty. `"level"`: kept as `Unknown`. |
| `two_digit_yob_to_19xx` | `False` | Expand two-digit yob 20-98 to 19xx. Decide with the cohort owner. |
| `diag_age_tol` | `1` | Years of slack for `diag_age` vs `diag_yr - yob` |
| `control_means_control` | `"1"` | Value of `control` meaning a control (`"0"` or `"1"`). The case code is the other one. |
| `shift_min_hits` | `3` | Quarantined shift-signature fields in one row that mark a suspected column shift |
| `year_lo`, `age_max`, `count_max` | 1900, 110, 200 | Plausible ranges |
| `serial_lo`, `serial_hi` | 20000, 60000 | Window treated as an Excel date serial |

`current_year` is taken from today's date, so year ranges move forward on their own.

## The three rule files

### `field_registry.csv`

Columns: `field, kind, privacy, flags, sentinels, placeholders, owner, description`.

- **kind**: `identifier`, `group_key`, `category`, `binary`, `bool_text`, `pipeline_text`, `year`, `age`, `count`, `free_text`, `derived`.
- **flags** (join with `+`):
  - `deferred`: still cleaned, but left out of summaries and decisions.
  - `hide_values`: never list this field's levels in share-safe mode.
  - `reject_year`: a 4-digit year inside this category field is quarantined.
  - `shift_signature`: counts toward `suspected_column_shift`.
- **sentinels** (codes meaning missing): blank uses the kind's default. `+a|b` adds to the default. `a|b` replaces the default.
- **placeholders**: `|`-separated text that is emptied and reported as an upstream export bug. `value`, `tbd` and `todo` apply to every field.
- **description**: `{CONTROL}` is replaced by `control_means_control`.
- Columns missing from the registry are typed automatically: `category` if 20 or fewer distinct values, otherwise `free_text`. Report 01 lists them under "Decisions needed".
- Registry rows that match no column are listed in report 01.
- The loader stops on duplicate fields, unknown kinds or unknown flags.

### `value_synonyms.csv`

**NOTE:** This file is consulted **before any cleaning rule** runs. It contains trusted, silent synonym mappings; changes here do **not** generate a change‑log entry.

Columns: `field, key, canonical`.

- `key` must be in normalized form: lowercase, apostrophes removed, `-` and `_` between letters turned into spaces, no spaces around `/`, no trailing `.`. Example: `Crohn's Disease` becomes `crohns disease`.
- For `binary` fields the canonical value is `0` or `1`. For category fields it is the label.
- Category variants with no synonym are merged to the most frequent variant, preferring a properly cased one.

### `value_maps_approved.csv`

**NOTE:** This file is consulted **after the generic cleaning rules** (as part of the “approved‑map” stage). Each row represents a **human‑reviewed decision** and is logged (`approved_map` / `approved_null`). The release process requires all suggested mappings to be approved here.

Columns: `field, raw_value, approved_canonical`.

- Applies to `category` and `group_key` fields only.
- Matching is exact on `raw_value` (whitespace-cleaned, case-sensitive). Each case variant needs its own row.
- `approved_canonical` of `__NULL__` empties the cell (logged as `approved_null`). Any other text replaces the value (logged as `approved_map`).
- An approved value beats a synonym, but sentinels and null tokens are still handled first.
- Rows with a blank `approved_canonical` are ignored.
- The file must exist. If you have no approvals yet, keep a file with just the header row.

## Cleaning rules

Each cell passes through a resolver chosen by field kind:

1. **All kinds:** trim whitespace, normalize unicode, repair mojibake. Whitespace-only becomes empty, null-like tokens (`NA`, `N/A`, `.`, `#N/B`...) become empty, sentinels become empty, placeholders become empty.
2. **binary:** to `0`/`1` (accepts yes/no, true/false, y/n, 1.0 and so on, plus registry synonyms). Anything else is quarantined.
3. **bool_text:** to `True`/`False` text.
4. **year / age / count:**
   - Float-formatted integers are converted.
   - Excel serials and full dates in year fields are converted to a year.
   - Out-of-range values, a year in an age/count field, decimals and free text are quarantined.
   - `no` or `none` in a count field becomes `0`.
   - Two-digit yob is expanded only if `two_digit_yob_to_19xx` is set.
5. **category / group_key:** approved map, then year check, then synonym or variant merge. Multi-value cells (`;`, `|`, `,`) are flagged, not changed.
6. **identifier, free_text, pipeline_text, derived:** trimmed only. `derived` fields are passed through untouched.

Actions in the change log: `ok`, `normalize`, `convert`, `null`, `quarantine`, `flag`. `rule_legend.csv` lists every rule with its severity and remedy.

**Idempotency:** 02 cleans its own output a second time and asserts nothing changes. A failure means a rule is order-dependent.

## Cross-field checks and the analysis set

Checks are flagged only. Nothing is fixed, and each is written to `row_qc_flags.csv`. They cover:

- diagnosis age against `diag_yr - yob`;
- diagnosis before birth;
- surgery year against surgery flags and diagnosis year;
- diagnosis after review;
- smoking start/stop order and smoking start before birth;
- `smoking_ever` against smoking detail;
- cigarettes for a never-smoker;
- control against case diagnosis or affection;
- `Unaffected` diagnosis with `Affected` status.

`suspected_column_shift` marks rows where at least `shift_min_hits` shift-signature fields were quarantined. Other checks skip those rows.

`analysis_flags.csv` defines the default analysis set. A row is included if all of these hold:

1. It has a GMID.
2. It is not a suspected column shift.
3. `is_representative` is True.
4. `deprecate` is not True.
5. Case/control status is determinate.

The list is defined once in `checks.funnel_steps()`. Both `analysis_include` and the funnel in the briefing use it, and 04 warns if they disagree.

Case/control rule: control = `control == control_means_control` or `affection == Unaffected`. Case is the opposite code or `Affected`. If both apply, the row is a `conflict`. If neither applies, it is `undetermined`.

## Outputs (`hygiene_out/`)

| Script | Files | Sharing |
|---|---|---|
| 01 | `hygiene_report.md`, `hygiene_issues.csv`, `rule_legend.csv`, `value_map_suggestions.csv` | Review first (see Known limitations) |
| 02 | `cleaned_master_table.csv`, `cleaning_change_log.csv`, `cleaning_quarantine.csv`, `row_qc_flags.csv`, `analysis_flags.csv`, `cleaning_summary.json` | **Internal**: contain IDs and raw values |
| 03 | `data_dictionary.md/.csv/.json`, `controlled_vocabularies.csv` | Share-safe |
| 04 | `analyst_briefing.md`, `analyst_decisions.csv` | Share-safe |
| 05 | `diagnostics.md`, `issues_by_source.csv`, `suspect_shifted_rows.csv`, `check_samples.csv` | **Internal**: name sources and IDs |
| all | `manifest_<script>.json` | Share-safe |

- **Row references:** `row` is the 0-based row index. `source_line` is the line in the source CSV (`row + 2`, since the header is line 1). Join `analysis_flags.csv` on `row` only when `source_sha` matches.
- **Manifests:** each records source hash, approved-map hash, rules hash (all `hygiene/*.py` plus the registry and synonyms files), script hash and settings. The approved map is hashed separately from the rules hash. In share-safe mode no source filename is recorded.
- **Checking a rebuild:** compare `cleaned_master_table.csv` with your last accepted copy. Also check that `approved_map` and `approved_null` in `cleaning_summary.json` (under `cells_changed_by_rule`) are non-zero.

## Share-safe mode

With `share_safe = True`:

- Counts from 1 to 4 appear as `<5`, and percentages for those counts are blanked.
- Fields flagged `hide_values` do not list their levels in the data dictionary or controlled vocabularies.
- Source and batch names are not printed. The briefing reports only concentration shares.
- Rare levels are dropped from the data dictionary and controlled vocabularies.

Set it to `False` for internal work only.

## Known limitations

- **Hidden values in report 01.** The `examples` column of `hygiene_issues.csv` and the Top 15 table are masked by count only. Values from `hide_values` fields (such as `center`) can appear. `value_map_suggestions.csv` and report section 4 also list `center` values. Treat all of 01's outputs as internal until this is filtered.
- **Data dictionary conventions text.** The "changes" line names `field_registry.csv`, `value_synonyms.csv` and `config.py`, but not `value_maps_approved.csv`.
- **Missing dedup flags.** If the source has no `is_representative` column, every row is excluded from the analysis set without a warning.
- **Approved map lookup.** The match is exact and case-sensitive on the cleaned raw value, so a new case variant in the source will not be picked up until you add a row for it.


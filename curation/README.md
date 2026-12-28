# Late-Stage Phenotype Curation Pipeline

## Overview

This repository contains a four-script pipeline for curating, enriching, deduplicating, and auditing late-stage phenotype data in a consortium genomics setting. The pipeline operates on a central **Source of Truth (SOT)** master table and produces enriched, deduplicated, and missingness-audited outputs suitable for downstream analysis and data sharing.

---

## Pipeline Architecture

```
current_curated_master_table_broad_id_harmonized.csv
        │
        ▼
[1] best_derivatives_sot_merge.py
        │  Enriches SOT from corepheno + phenotype-v2
        ▼
current_curated_master_table_enriched.csv
        │
        ▼
[2] filter_to_outstanding.py
        │  Deduplicates, flags, and scores records
        ▼
current_curated_master_table_enriched_dedup_flagged.csv
        │
        ├──────────────────────────────────┐
        ▼                                  ▼
[3] merge_cid_redcap.py            [4] summary_missingness.py
        │  Matches REDCap exports          │  Missingness audit by investigator
        ▼                                  ▼
merge_outputs/                     missingness_summary_by_investigator.csv
```

> **Note:** `sanitize.py` is a standalone utility and can be run independently at any stage to redact PHI from CSV files before sharing.

---

## Scripts

### 1. `best_derivatives_sot_merge.py`

Enriches the SOT master table by filling missing values from two supplemental phenotype sources using a case-insensitive, all-for-all ID matching strategy.

**Inputs:**

| File                                        | Description           |
| ------------------------------------------- | --------------------- |
| `current_curated_master_table_broad_id_harmonized.csv` | SOT master table      |
| `corepheno.3a6a0d55c889.csv`                | Core phenotype export |
| `phenotype-v2_v2.csv`                       | Phenotype v2 export   |

**Outputs:**

| File                                                      | Description                          |
| --------------------------------------------------------- | ------------------------------------ |
| `current_curated_master_table_enriched.csv`               | SOT with filled values               |
| `missingness_reports/PRE_missingness_flat.csv`            | Pre-fill missingness by field        |
| `missingness_reports/PRE_missingness_by_investigator.csv` | Pre-fill missingness by investigator |
| `missingness_reports/PRE_missingness_by_center.csv`       | Pre-fill missingness by center       |
| `missingness_reports/POST_missingness_*.csv`              | Post-fill equivalents                |
| `missingness_reports/DELTA_missingness_*.csv`             | Change in missingness after fill     |
| `run.log`                                                 | Full execution log                   |

**Key behaviors:**

- ID matching uses normalized (lowercased, stripped) key columns; original ID columns are never modified.
- SOT ID columns matched: `niddk_cid`, `center_id`, `center_alt_id`, `subject_id_wes`
- Only `NA` cells in the SOT are filled; existing values are never overwritten.

---

### 2. `filter_to_outstanding.py`

Deduplicates records using Union-Find clustering across shared IDs and aliases, elects group representatives by phenotype completeness, and flags records by curation status.

**Inputs:**

| File                                        | Description                                              |
| ------------------------------------------- | -------------------------------------------------------- |
| `current_curated_master_table_enriched.csv` | Output from script 1                                     |
| `share_restricted_ids.txt` _(optional)_     | One ID per line — marks records as share-restricted      |
| `deprecate.txt` _(optional)_                | One GMID per line — marks records for deprecation        |
| `redcap_linked.txt` _(optional)_            | One ID per line — marks records already linked to REDCap |

**Output:**

| File                                                      | Description                          |
| --------------------------------------------------------- | ------------------------------------ |
| `current_curated_master_table_enriched_dedup_flagged.csv` | Fully flagged and deduplicated table |

**Columns added:**

| Column                 | Description                                                             |
| ---------------------- | ----------------------------------------------------------------------- |
| `duplicate_group_id`   | Representative GMID for the duplicate cluster                           |
| `is_duplicate`         | `True` if the record belongs to a multi-member cluster                  |
| `is_representative`    | `True` if this record is the elected cluster representative             |
| `dis_loc_completeness` | Count of non-null `dis_loc_*` fields (used for representative election) |
| `duplicate_on`         | Comma-separated list of ID fields that triggered the duplicate link     |
| `share_restricted`     | Flagged from `share_restricted_ids.txt`                                 |
| `deprecate`            | Flagged from `deprecate.txt`                                            |
| `redcap_linked`        | Flagged from `redcap_linked.txt`                                        |
| `outstanding`          | `True` if the record requires curation attention (see logic below)      |

**Outstanding logic** — a record is flagged `outstanding` when ALL of the following are true:

- `affection` ≠ `Unaffected`
- `control` ≠ `1`
- `diag_yr` is null
- `jewish` ≠ `Yes`
- `dis_location` is null
- `dis_extent` is null
- Not a duplicate, share-restricted, deprecated, or REDCap-linked

---

### 3. `merge_cid_redcap.py`

Matches REDCap export files against outstanding, non-deprecated SOT records using consortium IDs, producing per-study matched subsets and a cross-query summary.

**Inputs:**

| File                                                      | Description                                |
| --------------------------------------------------------- | ------------------------------------------ |
| `current_curated_master_table_enriched_dedup_flagged.csv` | Output from script 2                       |
| `ChoLabRecruitmentAnd_DATA_*.csv`                         | REDCap export — Cho Lab Recruitment        |
| `IBDGCParticipantRegi_DATA_*.csv`                         | REDCap export — IBDGC Participant Registry |
| `IlealPostOperativeSt_DATA_*.csv`                         | REDCap export — Ileal Post-Operative Study |
| `MechanismsOfMicrobio_DATA_*.csv`                         | REDCap export — Mechanisms of Microbiology |

**Outputs** (written to `merge_outputs/`):

| File                                  | Description                                    |
| ------------------------------------- | ---------------------------------------------- |
| `<study>_matched.csv`                 | REDCap rows matched to outstanding SOT records |
| `sot_cross_query_matched_summary.csv` | SOT records matched by any REDCap query        |

**Matching logic:**

- SOT is filtered to `outstanding == TRUE` and `deprecate` is empty before matching.
- A REDCap `consortium_id` is matched if it appears in any of `niddk_cid`, `center_id`, or `center_alt_id` (OR logic).

---

### 4. `summary_missingness.py`

Generates a per-investigator missingness summary for a defined set of curated phenotype variables.

**Input:**

| File                                                      | Description          |
| --------------------------------------------------------- | -------------------- |
| `current_curated_master_table_enriched_dedup_flagged.csv` | Output from script 2 |

**Output:**

| File                                      | Description                                              |
| ----------------------------------------- | -------------------------------------------------------- |
| `missingness_summary_by_investigator.csv` | Missingness % per variable per investigator, with totals |

The output table includes:

- One row per investigator showing missingness % for each variable.
- A `TOTAL MISSING %` summary row.
- A `TOTAL COUNT PRESENT` row showing absolute non-null counts.

---

### 5. `sanitize.py` _(Standalone Utility)_

Scans all CSV files in a directory and redacts PHI in accordance with HIPAA Safe Harbor guidelines before sharing or archiving.

**Configuration** (edit at top of script):

| Variable     | Default            | Description                           |
| ------------ | ------------------ | ------------------------------------- |
| `INPUT_DIR`  | `./input_csvs`     | Directory containing CSVs to sanitize |
| `OUTPUT_DIR` | `./sanitized_csvs` | Destination for sanitized outputs     |

**PHI patterns redacted:**

- SSN, phone numbers, email addresses, IP addresses, URLs
- ZIP codes, VINs, MRNs, NPIs, DEA numbers
- Account numbers, license numbers, device serial numbers
- Ages over 89 (per HIPAA Safe Harbor)

**Date handling:**

- Columns identified as date columns (by name heuristic or content sampling) are converted to **year only**.
- Columns containing biometric or name-related keywords are flagged for manual review.

---

## Requirements

```
python >= 3.8
pandas
numpy
```

Install dependencies:

```bash
pip install pandas numpy
```

---

## Running the Pipeline

```bash
# Step 1 — Enrich SOT
python best_derivatives_sot_merge.py

# Step 2 — Deduplicate and flag
python filter_to_outstanding.py

# Step 3 — Match REDCap exports
python merge_cid_redcap.py

# Step 4 — Missingness audit
python summary_missingness.py

# Optional — Sanitize files for sharing
python sanitize.py
```

All scripts should be run from the directory containing the input CSV files.

---

## Notes

- Supplemental flag files (`share_restricted_ids.txt`, `deprecate.txt`, `redcap_linked.txt`) are optional. Missing files produce a warning and default to `False` for all records.
- `best_derivatives_sot_merge.py` writes a `run.log` to the working directory for full audit traceability.
- Temporary normalized key columns (suffix `__key`) are used internally for matching and are stripped from all output files.

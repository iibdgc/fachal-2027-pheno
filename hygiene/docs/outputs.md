# Outputs

The pipeline consists of six scripts. Each script produces a set of artefacts, some of which are intended for internal use only, while others are share‑safe.

| Script | Files produced | Sharing classification |
|---|---|---|
| **01** (`01_hygiene_report.py`) | `hygiene_report.md`, `hygiene_issues.csv`, `rule_legend.csv`, `value_map_suggestions.csv` | **Internal** – contains raw values and identifiers; review before sharing. |
| **02** (`02_apply_cleaning.py`) | `cleaned_master_table.csv`, `cleaning_change_log.csv`, `cleaning_quarantine.csv`, `row_qc_flags.csv`, `analysis_flags.csv`, `cleaning_summary.json` | **Internal** – contains IDs and raw values. |
| **03** (`03_build_data_dictionary.py`) | `data_dictionary.md`, `data_dictionary.csv`, `data_dictionary.json`, `controlled_vocabularies.csv` | **Share‑safe** – can be distributed publicly. The JSON now includes `revision`, `generatedDate`, and `author` metadata, and the CSV/MD include a `note` column for legacy field notes. |
| **04** (`04_analyst_briefing.py`) | `analyst_briefing.md`, `analyst_decisions.csv` | **Share‑safe** – contains only aggregated counts. |
| **05** (`05_diagnostics.py`) | `diagnostics.md`, `issues_by_source.csv`, `suspect_shifted_rows.csv`, `check_samples.csv` | **Internal** – includes source IDs and detailed counts. |
| **06** (`06_review_packet.py`) | A collection of markdown reports, HTML worksheets, and `open_items.csv` under `review/` and `logs/` directories (the packet is a share‑safe HTML bundle) | **Internal** (review packets) – may contain identifiers; the `share_safe` flag determines masking. |
| **Release** (`--release`) | Copies a curated subset of the above files into `hygiene_out/release/` and writes `RELEASE.txt` with hash snapshots. | Intended for distribution; all files in this folder are share‑safe. |

For a complete inventory of generated artefacts, see the `hygiene_out/` directory after a run.

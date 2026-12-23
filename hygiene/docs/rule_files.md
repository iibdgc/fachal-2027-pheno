# Rule files – detailed guide

The hygiene pipeline is driven by **five** human‑editable CSV files housed in the `rules/` directory.  Each file encodes a distinct aspect of the cleaning contract, and understanding their structure is essential for extending or troubleshooting the pipeline.

| File | What it contains | How it is used | Typical editing workflow |
|------|------------------|----------------|--------------------------|
| `field_registry.csv` | Column‑level metadata: data type, privacy flag, sentinel codes, placeholders, free‑form description, optional **note** column for legacy annotations, and a **`drop_column`** flag (if set to `1` the column is removed from all outputs). | Parsed by `hygiene/registry.py` to build the **field registry** object that drives validation, cleaning, and dictionary generation. | • Add a new column by appending a row with the column name and metadata.<br>• Update a description or change the `unknown_policy` for a field.<br>• Set `drop_column=1` to permanently omit a column. |
| `value_synonyms.csv` | Mapping of raw string values to canonical, cleaned labels (e.g., `"Yes" → "1"`, `"No" → "0"`). One‑to‑many mappings are allowed; the first match wins. | During cleaning (`02_apply_cleaning.py`) every cell is looked up here before any other rule is applied. | • Review suggestions in `value_map_suggestions.csv` (produced by `--discover`).<br>• Add or edit rows to normalise new raw values.<br>• Remove obsolete mappings to prevent accidental recoding. |
| `magic_number_thresholds.csv` | Numeric thresholds that configure pipeline behaviour: share‑safe masking limits, vocabulary truncation caps, two‑digit YOB handling, issue‑group sizes, etc. Columns are `parameter` and `default`. | Loaded at runtime by `Settings.__post_init__()`; overrides corresponding defaults in `hygiene/config.py`. | • Edit a threshold value directly in the CSV – the pipeline will pick up the change on the next run.<br>• Add a new `parameter` row only if you have added a matching attribute to `Settings`. |
| `record_overrides.csv` | Row‑specific overrides: `gmid`, column name, and the replacement value to force. Used for manual corrections that cannot be expressed via generic rules. | Applied after the generic cleaning step (`02_apply_cleaning.py`). Overrides take precedence over `value_synonyms`. | • Identify a problematic row (e.g., from the diagnostics report).<br>• Add a line specifying the GMID, the column, and the corrected value. |
| `decision_log.csv` | Log of decisions made during diagnostics (open items, disagreements, policy choices). Columns include `id`, `status`, `notes`, `owner`, and timestamps. | Read by `06_review_packet.py` to build the analyst‑facing briefing and to enforce the release gate (all open items must be resolved). | • When a diagnostic flag is raised, record the decision here.<br>• Change `status` to `decided` or `deferred` once resolved. |

**Deprecated file**

* `value_maps_approved.csv` – an older second‑stage mapping file that has been removed. All of its functionality has been folded into `value_synonyms.csv`. The repository no longer references this file.

---

### How to navigate & edit
1. **Open the CSV in a spreadsheet or a text editor** – the first line is always the header.
2. **Validate your edits** – after any change, run `python hygiene/run_all.py --discover` to surface any new issues.
3. **Commit the updated CSVs** – they are part of the pipeline's source of truth and must be version‑controlled.

Refer to the **Configuration** page for how these files interact with the `Settings` object.

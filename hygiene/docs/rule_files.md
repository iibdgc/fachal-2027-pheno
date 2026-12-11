# Rule files

The pipeline’s behaviour is driven by three human‑editable CSV files located in the `rules/` directory:

| File | Role |
|------|------|
| `field_registry.csv` | Describes each column: type, privacy flags, sentinel codes, placeholders, owner, free‑form description, and an optional **note** field that captures legacy annotations. See the **Field registry** section in the main README for column definitions. A new **`drop_column`** flag can be added to a field to remove that column entirely from all pipeline outputs (cleaned table, data dictionary, controlled vocabularies). |
| `value_synonyms.csv` | The **sole** value‑normalisation mechanism. Maps raw strings to canonical labels (often `0/1` or a short category). The cleaning step looks up each raw value in this dictionary before applying any other rule. |
| `magic_number_thresholds.csv` | Lists numeric thresholds that control truncation, issue reporting, share‑safe masking, etc. The `Settings` dataclass loads this CSV at runtime and overwrites the corresponding default attributes. |

A fourth file, `record_overrides.csv`, can be used to record manual overrides for specific rows; it is optional.

**Deprecated file**

* `value_maps_approved.csv` – previously held a second‑stage approved‑mapping. It has been removed; any functionality it provided is now available through `value_synonyms.csv`. The README and other docs have been updated to reflect this change.

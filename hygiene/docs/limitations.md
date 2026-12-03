# Known limitations

* **Hidden values in report 01** – The `examples` column of `hygiene_issues.csv` and the *Top 15* table are masked by count only. However, values from fields flagged `hide_values` (e.g., `center`) can still appear in `value_map_suggestions.csv` and report section 4. Treat all of the 01 outputs as **internal** until additional filtering is applied.
* **Data dictionary text** – The description of *changes* mentions `field_registry.csv`, `value_synonyms.csv`, and `config.py`, but omits the now‑removed `value_maps_approved.csv`. The documentation has been updated to reflect its removal.
* **Missing `decision_log.csv`** – The pipeline will create an empty decision‑log dataframe if the file is absent, but the README previously referenced it as a required file. A stub file with the correct header has been added to avoid confusion.
* **Synonym lookup case‑sensitivity** – Matching is case‑sensitive after the initial cleaning step. New case variants must be added to `value_synonyms.csv` to be recognised.
* **Missing `is_representative` column** – If the source data lack this column, every row is excluded from the analysis set without a warning. Users should ensure the column exists or modify the pipeline accordingly.

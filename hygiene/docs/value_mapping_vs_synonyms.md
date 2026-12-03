# Value Synonyms (the sole value‑normalization mechanism)

The hygiene pipeline now relies **only on** the synonym file
`rules/value_synonyms.csv` for all raw‑to‑canonical value transformations.

| File | Purpose | When it is applied |
|------|---------|-------------------|
| `rules/value_synonyms.csv` | **Synonym table** – maps many possible raw strings for a given field to a simple canonical representation (often `0/1` or a short label). It is used by the binary, bool_text, and category resolvers. | Applied early in `cleaning.py` via the `spec.synonyms` dictionary. The mapping is field‑specific and limited to *synonym* replacement. |

## Why the change?
* The previous **approved‑mapping** file (`(now removed)` / `value_normalizations.csv`) performed a field‑specific raw‑to‑canonical replacement that was functionally identical to what can be expressed in `value_synonyms.csv`. Maintaining two separate files caused redundancy and confusion.
* By consolidating to a single synonym file we:
  - Remove duplicate entries.
  - Make the normalization process easier to audit.
  - Keep the ability to force a value to be treated as missing by using a special canonical such as `__NULL__` directly in the synonym file (or by handling it in the pipeline’s existing *unknown_to_null* logic).

## How it works in the pipeline
1. **Loading** – `registry.py` reads `value_synonyms.csv` and merges the entries into each field’s `spec.synonyms` dictionary.
2. **Resolution** – During cleaning, resolvers first apply any pre‑checks (blank, null tokens, etc.) and then look up the raw value in the synonym dictionary. If a match is found, the canonical is returned; otherwise the original value is kept.
3. **No approved mappings** – The `load_approved()` function now returns an empty mapping, and the pipeline skips the second‑stage "approved" lookup.

## Editing the synonym file
* To add a new canonical mapping for a specific raw value, append a line:
```csv
field,key,canonical
smoking,Maybe,Unknown
```
* To force a value to be treated as missing, you can map it to `__NULL__` (the cleaning code will treat this as a null during the synonym step).
* Save the file and re‑run the pipeline – the changes take effect automatically.

---

*All other documentation (e.g., the magic‑number thresholds) remains unchanged.*
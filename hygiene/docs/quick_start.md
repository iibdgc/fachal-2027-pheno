# Quick start

```bash
python run_all.py              # production: runs scripts 02 → 03 → 04 (rules unchanged)
python run_all.py --discover   # runs 01 and 05 first (use after new data or rule change)
python run_all.py --release    # builds everything and packages a release under `hygiene_out/release/`
```

The **workflow** is:

1. **Discover** – `--discover` generates `value_map_suggestions.csv`, the hygiene report and diagnostics.
2. **Review** the suggestions and edit `rules/value_synonyms.csv` as needed.
3. **Decide** any open settings (see the *Diagnostics* step 3 for two‑digit YOB handling).
4. **Freeze & produce** – run `python run_all.py` without `--discover` to create the final cleaned table and analyst briefing.
5. **Release** – once all open items are resolved, run `python run_all.py --release` to copy the canonical artefacts to `hygiene_out/release/`.

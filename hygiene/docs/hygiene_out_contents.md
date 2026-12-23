# Hygiene output directory – non‑release artefacts

The pipeline writes *many* intermediate files under `hygiene/hygiene_out/`.  Only the `data_product/` sub‑folder is intended for public distribution (via Zenodo).  The remaining directories contain internal logs, diagnostic reports, and the full review packet.  They are valuable for troubleshooting, auditing, and analyst communication.

## 📂 Directory layout (after a full run)
```
 hygiene_out/
 ├─ review/               # Human‑readable reports, worksheets, HTML packet
 │   ├─ hygiene_report.md          # Detailed issue report (internal)
 │   ├─ diagnostics.md            # Diagnostic summary and suggested mappings
 │   ├─ analyst_briefing.md       # Summary of decisions needed from analysts
 │   ├─ open_questions.md        # Unresolved questions awaiting curation input
 │   ├─ packet.html               # Full review packet (HTML bundle)
 │   └─ *.csv/.md/.html          # Various auxiliary tables & worksheets
 │
 ├─ logs/                 # Provenance, manifests, and run‑time logs
 │   ├─ version_info.txt          # Run date & Git SHA
 │   ├─ manifest_01_hygiene_report.json
 │   ├─ manifest_02_apply_cleaning.json
 │   ├─ manifest_03_build_data_dictionary.json
 │   ├─ manifest_04_analyst_briefing.json
 │   ├─ manifest_05_diagnostics.json
 │   ├─ manifest_06_review_packet.json
 │   ├─ open_items.csv            # Items that must be resolved before release
 │   └─ *.csv/.json               # Additional QC tables (rule_legend, controlled_vocabularies, etc.)
 │
 └─ data_product/          # **Share‑safe** release package (public Zenodo archive)
     ├─ master_pheno_table.csv
     ├─ data_dictionary/ …
     ├─ data_schema/ …
     ├─ id_map/ …                # *Not* shipped to Zenodo – contains GMID ↔ identifier mappings
     └─ README.md                # Generated description of the data product
```

## What each top‑level folder is for
- **`review/`** – All documentation intended for internal stakeholders (analysts, data owners).  It includes the full HTML packet that aggregates the hygiene report, diagnostics, and analyst briefing.  Because it may contain raw identifiers, it is **not** part of the public release.
- **`logs/`** – Machine‑generated manifests that capture the exact input‑output mapping for every script, plus a `version_info.txt` file for reproducibility.  Useful for debugging and for the CI pipeline to verify that a given commit produces the same artefacts.
- **`data_product/`** – The curated, share‑safe artefact set that is uploaded to Zenodo.  It contains only de‑identified phenotype data (`master_pheno_table.csv`) and documentation that does not leak identifiers.  The `id_map/` directory lives here **but is explicitly omitted** when the Zenodo zip is built (see the Deployment guide).

---

### When to look at which folder
| Situation | Folder to inspect |
|-----------|-------------------|
| You need to understand why a particular row was flagged or altered | `review/` (e.g., `hygiene_report.md` or `diagnostics.md`). |
| You want to verify that the pipeline ran with the correct code version and settings | `logs/` – check `version_info.txt` and the manifest JSON files. |
| You are preparing the public data release or reproducing it locally | `data_product/` – this is the only folder that should be zipped and uploaded. |
| You need the GMID‑to‑identifier cross‑walk for downstream analysis (internal use only) | `data_product/id_map/` – keep this directory out of any public archive.

---

### Helpful commands
```bash
# List all internal reports
ls hygiene/hygiene_out/review/

# Show provenance of the last run
cat hygiene/hygiene_out/logs/version_info.txt

# Verify that the Zenodo build script will exclude the identifier map
grep -A2 "exclude='id_map/'" hygiene/.github/workflows/zenodo_deploy.yml
```

Keep this page up‑to‑date whenever the pipeline adds new intermediate artefacts.

# Zenodo Deployment Guide

## Purpose

This document describes how the **IBD phenotype hygiene pipeline** is built and released as a share‑safe data product on Zenodo. The workflow ensures that the final product contains only de‑identified phenotype information; identifier mappings (`id_map/`) are deliberately excluded to protect any PHI‑sensitive data.

## GitHub Actions workflow

- **File:** `.github/workflows/zenodo_deploy.yml`
- **Trigger:** Manual (`workflow_dispatch`) with optional inputs `version` and `release_notes`.
- **Key steps:**
  1. Checkout the repository.
  2. Set up Python 3.11 and install dependencies (`pandas`, `pyarrow`, `requests`).
  3. Install `uv` and execute the hygiene pipeline in *skip‑review* mode:
     ```bash
     cd hygiene
     uv run ./run_all.py --skip-review
     ```
  4. Assemble a temporary directory containing everything under `hygiene/hygiene_out/data_product/` **except** the `id_map/` folder.
  5. Add the helper script `scripts/query_id_map.py` to the archive (useful for downstream users).
  6. Create a `fachal-2027‑pheno.zip` archive and upload it to a new version of the Zenodo deposition with ID **25361661**.
  7. Publish the new deposition, making the ZIP publicly available.

## Input source

The hygiene pipeline expects as input the curated phenotype table produced by the **[@curation](../curation)** module. Ensure the latest version of the curated table is present at the repository root as `current_curated_master_table_enriched_dedup_flagged.csv` before triggering the workflow.

## Output layout on Zenodo

The ZIP archive contains the following top‑level structure (mirroring the on‑disk `data_product/` layout):

```
data_product/
├─ master_pheno_table.csv          # Share‑safe phenotype table (no direct identifiers)
├─ data_dictionary/
│   ├─ data_dictionary.csv
│   ├─ data_dictionary.md
│   └─ data_dictionary.html
├─ data_schema/
│   ├─ data_schema.json
│   ├─ schema_metadata.json
│   └─ legacy_schema/
│       └─ core-phenotype-schema-v1.1.pdf
└─ README.md                       # This guide describing the layout
```

**Note:** The `id_map/` directory (containing GMID ↔ identifier mappings) is **not** included in the Zenodo release to keep potentially sensitive identifier information private.

## How to reproduce locally

If you wish to generate the exact same ZIP without using GitHub Actions:

1. Run the hygiene pipeline locally (skip the review packet if you only need the data product):
   ```bash
   cd hygiene
   uv run ./run_all.py --skip-review
   ```
2. Assemble the archive manually:
   ```bash
   TMPDIR=$(mktemp -d)
   mkdir -p "$TMPDIR/data_product"
   rsync -av --exclude='id_map/' hygiene/hygiene_out/data_product/ "$TMPDIR/data_product/"
   cp hygiene/scripts/query_id_map.py "$TMPDIR/"
   cd "$TMPDIR"
   zip -r fachal-2027-pheno.zip .
   mv fachal-2027-pheno.zip /desired/location/
   ```

You can then upload the ZIP to Zenodo via their web UI or API.

---

*Generated on $(date) – keep this file in sync with any changes to the deployment workflow.*
# IBDGC Fachal‑2027‑Pheno Pipeline

## Overview

This repository houses **two complementary pipelines**:

1. **🧹 Hygiene pipeline** – cleans the curated phenotype table, generates a share‑safe data product, and produces analyst‑facing briefings. Most external users (researchers, data‑share portals) will interact with the **hygiene data product**.
2. **🔬 Curation pipeline** – prepares the raw master table (enrichment, deduplication, missingness audits) that serves as input to the hygiene step.

Both pipelines are deterministic and rule‑driven; they are wired together so that the output of the **curation** stage (`current_curated_master_table_enriched_dedup_flagged.csv`) becomes the input for the **hygiene** stage.

---

## 📚 Where to start?

| Audience                                                | Goal                                                                  | Where to go                                                     |
| ------------------------------------------------------- | --------------------------------------------------------------------- | --------------------------------------------------------------- |
| **Data consumers** (want the final, share‑safe dataset) | Download the Zenodo release and understand its contents.              | → **[Hygiene – data product documentation](hygiene/README.md)** |
| **Analysts / internal reviewers**                       | Inspect intermediate reports, logs, and make decisions on open items. | → **[Hygiene – full documentation hub](hygiene/README.md)**     |
| **Curators / pipeline developers**                      | Run or modify the curation scripts that produce the input table.      | → **[Curation pipeline README](curation/README.md)**            |

The majority of users will likely land on the **Hygiene hub** to explore the data product, but the **Curation README** provides the full end‑to‑end context.

---

## Quick‑Start (Hygiene)

```bash
# Clone the repository (once)
git clone https://github.com/IBDGC/fachal-2027-pheno.git
cd fachal-2027-pheno

# Create a fresh virtual environment (recommended)
python -m venv .venv
source .venv/bin/activate

# Install UV (if not already installed) and the exact dependencies from the lock file (preferred)
pip install uv
uv pip install -r hygiene/uv.lock
# If you prefer classic pip, you can generate a requirements file once:
#   uv export --format=requirements > requirements.txt
#   pip install -r requirements.txt

# Ensure the curated phenotype CSV is present (produced by the curation pipeline)
# It should be named `current_curated_master_table_enriched_dedup_flagged.csv`
# The curation pipeline now pulls the source SOT from:
# `s3://fachal-2027-pheno/curation-pheno-source-fragments/current_curated_master_table_broad_id_harmonized.csv`
# This file is downloaded, enriched, and the final flagged CSV is uploaded to `curation-output-intermediate/`.

# Run the hygiene pipeline – basic usage
python hygiene/run_all.py
```

See the **[Hygiene quick‑start guide](hygiene/docs/quick_start.md)** for a step‑by‑step walkthrough, flag explanations, and how to produce a Zenodo release.

---

## Configuration

The pipeline reads its configuration from **`hygiene/config.py`**, exposed as the `CFG` object. The most commonly used fields are listed below; for a full table see [`hygiene/docs/configuration.md`](hygiene/docs/configuration.md).

| Config field            | Meaning                                                                 |
| ----------------------- | ----------------------------------------------------------------------- |
| `CFG.source_path`       | Path to the raw phenotype CSV supplied by the user.                     |
| `CFG.out_dir`           | Root output directory where all artifacts are written (`hygiene_out/`). |
| `CFG.registry_path`     | CSV defining column‑level cleaning contracts.                           |
| `CFG.synonyms_path`     | CSV mapping synonymous column names.                                    |
| `CFG.overrides_path`    | CSV with manual overrides for specific values.                          |
| `CFG.decision_log_path` | CSV logging decisions for ambiguous records.                            |

---

## Generated Outputs

All results are placed under `hygiene/hygiene_out/`. A high‑level overview of the internal vs. share‑safe artefacts is available in the **[Hygiene output contents guide](hygiene/docs/hygiene_out_contents.md)**.

---

## Repository Inventory

(Inventory maintained internally; see repository file tree for details.)

## Further Documentation

(Additional detailed documentation is available within the `hygiene/docs/` hierarchy.)

---

## _Generated from the documentation ledger (DOC‑M1) based on `m1-orchestration.md` and the repository inventory._

## Quick‑Start (alternative minimal example)

If you already have an environment set up, you can run the pipeline directly:

```bash
python hygiene/run_all.py
```

For a full step‑by‑step setup, see the **Hygiene Quick‑Start** block earlier in this file.

### Important CLI Flags

| Flag            | Description                                                                                                       |
| --------------- | ----------------------------------------------------------------------------------------------------------------- |
| `--discover`    | Runs auxiliary discovery scripts (`01_hygiene_report.py`, `05_diagnostics.py`) before the core pipeline.          |
| `--release`     | Packages the contents of `hygiene_out/` into a share‑safe archive.                                                |
| `--skip-review` | Skips the final review‑packet generation step.                                                                    |
| `--share-safe`  | When `False`, the original source CSV filename is retained in the manifest; set to `True` to omit it for privacy. |

---

## Configuration

The pipeline reads its configuration from **`hygiene/config.py`**, exposed as the `CFG` object. The most commonly used fields are:

| Config field            | Meaning                                                                 |
| ----------------------- | ----------------------------------------------------------------------- |
| `CFG.source_path`       | Path to the raw phenotype CSV supplied by the user.                     |
| `CFG.out_dir`           | Root output directory where all artifacts are written (`hygiene_out/`). |
| `CFG.registry_path`     | CSV defining column‑level cleaning contracts.                           |
| `CFG.synonyms_path`     | CSV mapping synonymous column names.                                    |
| `CFG.overrides_path`    | CSV with manual overrides for specific values.                          |
| `CFG.decision_log_path` | CSV logging decisions for ambiguous records.                            |

The orchestration documentation provides entry‑point, internal‑dependency, and data‑contract details.

---

## Generated Outputs

All results are placed under `hygiene_out/`:

- `cleaned_table.csv` – phenotype table after cleaning and overrides.
- `rules/decision_log.csv` – curated decisions log.
- `review/` – markdown and HTML files produced by the reporting subsystem.
- `share_safe/` – optional privacy‑preserving archive (created with `--release`).

Refer to the Reporting documentation for a complete list of output files.

---

## Repository Inventory

(Repository file tree can be explored directly on GitHub.)

## Further Documentation

(Additional documentation resides under `hygiene/docs/`.)

---

_Generated from the documentation ledger (DOC‑M1) based on `m1-orchestration.md` and the repository inventory._

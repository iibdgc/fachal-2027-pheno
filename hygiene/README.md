# IBD phenotype table hygiene pipeline

Cleans the curated master phenotype table, documents what was changed and why, and produces an analyst‑facing briefing. The pipeline is driven entirely by five human‑editable CSV files located in the `rules/` directory.

## Quick start

See the **[Quick start guide](docs/quick_start.md)** for command‑line examples and the recommended workflow.

## Environment setup (run from the repository root)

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

# Run the hygiene pipeline
python hygiene/run_all.py
```


## Layout

The repository contains the following top‑level components:

```
01_hygiene_report.py          # What is wrong with the source, and what the cleaner did
02_apply_cleaning.py          # Writes the cleaned table, change log, row flags (INTERNAL)
03_build_data_dictionary.py   # Data dictionary and controlled vocabularies
04_analyst_briefing.py        # Decisions needed from analysts, with row/cell counts
05_diagnostics.py             # Evidence for data‑owner questions (INTERNAL)
06_review_packet.py           # Full review packet for internal consumption
run_all.py                    # Orchestrates the scripts in order

rules/
  field_registry.csv          # Field definitions and policies (now includes a `note` column for legacy annotations)
  value_synonyms.csv          # Canonical value mappings (sole normalisation source)
  magic_number_thresholds.csv # Numeric thresholds that control pipeline behaviour
  record_overrides.csv        # Optional manual overrides
  decision_log.csv            # Decision‑log tracking (generated stub if missing)
```

## Where to change things

Documentation for each rule file lives in **[Rule files](docs/rule_files.md)**.

## Workflow

The recommended workflow is described in **[Quick start guide](docs/quick_start.md)**.

## Configuration

All configurable settings are defined in `hygiene/config.py`. A concise table is available in **[Configuration](docs/configuration.md)**.

## Cleaning rules

The cell‑level cleaning logic is summarised in **[Cleaning rules](docs/cleaning_rules.md)**.

## Cross‑field checks

See **[Cross‑field checks](docs/cross_field_checks.md)** for a description of the QC checks and the analysis‑set definition.

## Outputs

A concise overview of *all* artefacts produced by the pipeline (both internal and share‑safe) is available in the **[Hygiene output contents guide](docs/hygiene_out_contents.md)**.

A full inventory of script outputs and their sharing classification is in **[Outputs](docs/outputs.md)**.

## Directory layout (post‑run)

```
├─ hygiene_out/
│   ├─ review/               # Human‑readable artefacts (reports, worksheets, packet.html, etc.)
│   ├─ logs/                 # Process‑level logs, manifests, provenance (version_info.txt, open_items.csv, …)
│   └─ data_product/         # Share‑safe release package
│       ├─ master_pheno_table.csv                # Phenotype‑only table (no direct identifiers)
│       ├─ data_dictionary/                        # Human‑readable documentation
│       │   ├─ data_dictionary.csv   # Tabular field dictionary
│       │   ├─ data_dictionary.md    # Markdown version of the dictionary
│       │   └─ data_dictionary.html  # HTML rendering of the dictionary
│       ├─ data_schema/                            # Machine‑enforceable contract
│       │   ├─ data_schema.json      # JSON schema defining field types, constraints, etc.
│       │   ├─ schema_metadata.json  # Version, author, generation date of the schema
│       │   └─ legacy_schema/        # Legacy PDF for reference
│       │       └─ core-phenotype-schema-v1.1.pdf
│       ├─ id_map/                                 # Identifier map outputs
│       │   ├─ id_map_long.csv   # Long‑format CSV (one row per identifier value)
│       │   ├─ id_map.json       # Nested JSON per GMID
│       │   └─ id_map.parquet    # Columnar Parquet (fast reads, same content as CSV/JSON)
│       └─ README.md          # This guide, describing the layout and helper tools
```

These directories replace the older `machine/` layout and make it clear which files are intended for downstream consumption versus internal auditing.

**Identifier field harmonization:** `center_id`, `orig_sample_id`, and `center_sample_id` are all local identifiers supplied by contributing centers. They represent the same class of internal sample reference. Throughout curation, these identifiers have been reconciled where possible; any residual discrepancies should be examined on a case‑by‑case basis in consultation with the originating institution or investigator.

## Helper scripts

The repository ships a few lightweight command‑line utilities in the `scripts/` folder.

### `scripts/query_id_map.py`

A small Python tool to query the identifier map produced by the pipeline. It can:
* Perform forward look‑ups by GMID (single, comma‑separated, or `@file` list).
* Do reverse look‑ups to find which GMIDs contain a given identifier value.
* Filter results by identifier type (e.g., `alias`, `vcf_sample_id`).
* Show a quick summary of the map (`--stats`).
* Export results to CSV or JSON (`--output`).

Typical invocations:
```
python scripts/query_id_map.py GM100-3361
python scripts/query_id_map.py GM100-3361,GM100-3936 --type alias
python scripts/query_id_map.py @gmid_list.txt --output matches.csv
python scripts/query_id_map.py --reverse C828345-852698
python scripts/query_id_map.py --stats
```

The script automatically detects the available ID‑map format (Parquet → JSON → CSV) under `hygiene_out/data_product/id_map` and falls back gracefully if a format is missing.

## Share‑safe mode

Details of the privacy‑preserving `share_safe` mode are in **[Share‑safe mode](docs/share_safe.md)**.

## Deployment & release

The production version of the hygiene pipeline is run via the GitHub Actions workflow **[Zenodo deployment](.github/workflows/zenodo_deploy.yml)**. The workflow builds the share‑safe data product, uploads a ZIP archive to the Zenodo record **#25361661**, and deliberately excludes the `id_map/` directory to keep PHI‑sensitive identifiers private. The pipeline ingests the curated phenotype table produced by the **[@curation](../curation)** module.

See the new **[Deployment guide](docs/zenodo_deployment.md)** for details.

## Known limitations

Open issues and current limitations are listed in **[Known limitations](docs/limitations.md)**.

---

*This README now serves as a navigation hub; each topic is elaborated in the linked pages.*

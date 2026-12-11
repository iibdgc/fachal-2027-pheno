# IBD phenotype table hygiene pipeline

Cleans the curated master phenotype table, documents what was changed and why, and produces an analyst‑facing briefing. The pipeline is driven entirely by three human‑editable CSV files located in the `rules/` directory.

## Quick start

See the **[Quick start guide](docs/quick_start.md)** for command‑line examples and the recommended workflow.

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

A full inventory of script outputs and their sharing classification is in **[Outputs](docs/outputs.md)**.

## Output directory layout

After a successful run, the `hygiene_out/` folder contains three top‑level directories:

- **`review/`** – human‑readable review artefacts (reports, worksheets, `packet.html`, etc.).
- **`logs/`** – process‑level logs, manifests, and provenance information (including `version_info.txt`).
- **`data_product/`** – the final, share‑safe release package: cleaned master table, machine‑enforceable schema (`data_schema.json`), data dictionary files, legacy schema PDF (in `legacy_schema/`), and metadata.

These directories replace the older `machine/` layout and make it clear which files are intended for downstream consumption versus internal auditing.

## Share‑safe mode

Details of the privacy‑preserving `share_safe` mode are in **[Share‑safe mode](docs/share_safe.md)**.

## Known limitations

Open issues and current limitations are listed in **[Known limitations](docs/limitations.md)**.

---

*This README now serves as a navigation hub; each topic is elaborated in the linked pages.*

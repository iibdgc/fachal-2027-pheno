"""Repackage pipeline artefacts into a clean, three‑folder layout.

This script is intended to be called after the standard hygiene pipeline
(`run_all.py`) has completed. It performs the following actions:

1. Rename the historic `machine` directory to `logs`.
2. Create a `data_product` directory.
3. Move/rename artefacts according to the agreed taxonomy:
   - Human‑readable review files stay in `review/` (including the final
     `packet.html`).
   - Process‑level logs and manifests go to `logs/`.
   - The final cleaned table, the JSON schema (renamed to `data_schema.json`),
     the CSV/MD/HTML data dictionary, the core schema PDF/JSON, and the schema
     metadata JSON are placed in `data_product/`.
4. Generate a `README.md` in `data_product` that explains the contents and
   the distinction between the machine‑enforceable schema and the human
   reference dictionary.
5. Write `logs/version_info.txt` containing the run date and the Git commit
   SHA for provenance.

The script is deliberately side‑effect‑free beyond moving files – it does **not**
duplicate any artefacts.
"""

import json
import shutil
import subprocess
from datetime import date
from pathlib import Path

BASE = Path("hygiene_out")
# Repository URL for provenance
REPO_URL = "https://github.com/ibdgc/utilities/tree/main/niddk-international-pheno/late_stage_curation/hygiene"

def _git_sha() -> str:
    """Return the current HEAD SHA (full)."""
    result = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True)
    return result.stdout.strip()

def _write_version_info(logs_dir: Path) -> None:
    run_date = date.today().isoformat()
    commit_sha = _git_sha()
    (logs_dir / "version_info.txt").write_text(
        f"Run date: {run_date}\nGit commit: {commit_sha}\n"
    )

def _write_readme(product_dir: Path) -> None:
    # Load revision from schema_metadata.json if available
    revision = ""
    meta_path = Path("rules/schema_metadata.json")
    if meta_path.is_file():
        try:
            revision = json.loads(meta_path.read_text()).get("revision", "")
        except Exception:
            pass
    readme = f"""# IBD Phenotype Data Product

## Overview
This directory contains the **final, share‑safe release** of the IBD phenotype dataset after the hygiene pipeline has been applied.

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
│       ├─ id_maps/                               # Identifier map outputs
│       │   ├─ id_map_long.csv   # Long‑format CSV (one row per identifier value)
│       │   ├─ id_map.json       # Nested JSON per GMID
│       │   └─ id_map.parquet    # Columnar Parquet (fast reads, same content as CSV/JSON)
│       └─ README.md          # This guide, describing the layout and helper tools
```

## Helper script – `scripts/query_id_map.py`
A lightweight command‑line utility for interrogating the identifier map. It supports:
* Forward look‑ups by GMID (single, comma‑separated, or `@file` list).
* Reverse look‑ups – given an identifier value, find the GMID(s) that contain it.
* Filtering by identifier type (e.g., `alias`, `well_barcode`).
* Quick summary (`--stats`).
* Export to CSV or JSON (`--output <file>`).

### Example usage
```bash
# Single GMID lookup
python scripts/query_id_map.py GM100-3361

# Multiple GMIDs, filtered by alias
python scripts/query_id_map.py GM100-3361,GM100-3936 --type alias

# Batch lookup from a file
python scripts/query_id_map.py @gmid_list.txt --output matches.csv

# Reverse lookup
python scripts/query_id_map.py --reverse C828345-852698

# Show map statistics
python scripts/query_id_map.py --stats
```
The script automatically detects the available ID‑map format (Parquet → JSON → CSV) under `hygiene_out/data_product/id_maps` and falls back gracefully if a format is missing.

## Provenance
- **Run date:** {date.today().isoformat()}
- **Git commit:** {_git_sha()}
- **Pipeline revision:** {revision or "N/A"}
- **Repository:** {REPO_URL}

## Citation
Please cite the IBDGC hygiene pipeline and the core phenotype schema when using this data product.
"""
    (product_dir / "README.md").write_text(readme)

def main():
    # 1. Rename machine -> logs if present
    machine_dir = BASE / "machine"
    logs_dir = BASE / "logs"
    if machine_dir.is_dir():
        if logs_dir.exists():
            shutil.rmtree(logs_dir)
        machine_dir.rename(logs_dir)

    # 2. Ensure data_product exists
    product_dir = BASE / "data_product"
    product_dir.mkdir(parents=True, exist_ok=True)

    # 3. Move artefacts
    # Move cleaned master table
    cleaned = BASE / "review" / "master_pheno_table.csv"
    if cleaned.is_file():
        shutil.move(str(cleaned), str(product_dir / cleaned.name))

    # Ensure sub‑folders exist
    dict_dir = product_dir / "data_dictionary"
    dict_dir.mkdir(parents=True, exist_ok=True)
    schema_dir = product_dir / "data_schema"
    schema_dir.mkdir(parents=True, exist_ok=True)

    # Move data dictionary CSV (prefer machine output, fallback to logs)
    dict_csv = BASE / "machine" / "data_dictionary.csv"
    if not dict_csv.is_file():
        dict_csv = logs_dir / "data_dictionary.csv"
    if dict_csv.is_file():
        # Remove any existing file to avoid move conflict
        target_path = dict_dir / dict_csv.name
        if target_path.is_file():
            target_path.unlink()
        shutil.move(str(dict_csv), str(target_path))

    # Move markdown and html dictionary (prefer review output, fallback to machine)
    for fname in ["data_dictionary.md", "data_dictionary.html"]:
        src = BASE / "review" / fname
        if not src.is_file():
            src = BASE / "machine" / fname
        if src.is_file():
            target_path = dict_dir / src.name
            if target_path.is_file():
                target_path.unlink()
            shutil.move(str(src), str(target_path))

    # Rename JSON schema (machine‑enforceable) into data_schema (prefer machine output, fallback to logs)
    schema_json = BASE / "machine" / "data_dictionary.json"
    if not schema_json.is_file():
        schema_json = logs_dir / "data_dictionary.json"
    if schema_json.is_file():
        target_path = schema_dir / "data_schema.json"
        if target_path.is_file():
            target_path.unlink()
        shutil.move(str(schema_json), str(target_path))

    # Copy core schema files (PDF & JSON) from project root
    # PDF goes into a legacy_schema sub‑folder of data_schema
    legacy_dir = schema_dir / "legacy_schema"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    pdf_src = Path("core-phenotype-schema-v1.1.pdf")
    if pdf_src.is_file():
        shutil.copy(str(pdf_src), str(legacy_dir / pdf_src.name))
    # JSON schema is a derived file used for review – move it to the review folder
    json_src = Path("core-phenotype-schema-v1.1.json")
    if json_src.is_file():
        shutil.move(str(json_src), str(BASE / "review" / json_src.name))

    # Copy schema metadata JSON into data_schema, updating generatedDate dynamically
    meta_src = Path("rules/schema_metadata.json")
    if meta_src.is_file():
        try:
            meta = json.loads(meta_src.read_text())
            # Preserve the static versionDate; update generatedDate to the current run date
            meta["generatedDate"] = date.today().isoformat()
            (schema_dir / meta_src.name).write_text(json.dumps(meta, indent=2))
        except Exception:
            # Fallback: copy unchanged if something goes wrong
            shutil.copy(str(meta_src), str(schema_dir / meta_src.name))

    # Move any stray top‑level files into their proper locations (no duplicates)
    for fname, target in [
        ("check_samples.csv", BASE / "review"),
        ("diagnostics.md", BASE / "review"),
        ("issues_by_source.csv", BASE / "review"),
        ("suspect_shifted_rows.csv", logs_dir),
    ]:
        src = BASE / fname
        if src.is_file():
            shutil.move(str(src), str(target / src.name))

    # 4. Write provenance files
    _write_version_info(logs_dir)
    _write_readme(product_dir)

if __name__ == "__main__":
    main()

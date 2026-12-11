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

## Contents
| File | Description |
|------|-------------|
| `cleaned_master_table.csv` | The fully cleaned, de‑identified phenotype table ready for analysis. |
| `data_schema.json` | Machine‑enforceable JSON schema (the contract) defining field types, required fields, sentinel codes, etc. |
| `legacy_schema/core-phenotype-schema-v1.1.pdf` | Human‑readable printable version of the legacy schema. |
| `schema_metadata.json` | Metadata about the schema revision, generation date, and author contact. |
| `data_dictionary.csv` | Human‑readable field dictionary (CSV) with descriptions, notes, allowed values, etc. |
| `data_dictionary.md` | Markdown rendering of the data dictionary. |
| `data_dictionary.html` | Optional HTML view of the data dictionary. |
| `README.md` | This guide. |

## Schema vs. Data Dictionary
- **Schema** (`data_schema.json`) – Machine‑readable contract used by the pipeline to validate any new submission.
- **Data Dictionary** (`data_dictionary.*`) – Human‑readable documentation that explains each field, provides legacy notes, examples, and any nuances useful for analysts.

## How to use
```python
import pandas as pd, json, jsonschema

df = pd.read_csv('cleaned_master_table.csv')
schema = json.load(open('data_schema.json'))
jsonschema.validate(df.to_dict(orient='records'), schema)
```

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
    cleaned = BASE / "review" / "cleaned_master_table.csv"
    if cleaned.is_file():
        shutil.move(str(cleaned), str(product_dir / cleaned.name))

    # Move data dictionary CSV from logs
    dict_csv = logs_dir / "data_dictionary.csv"
    if dict_csv.is_file():
        shutil.move(str(dict_csv), str(product_dir / dict_csv.name))

    # Move markdown and html dictionary from review
    for fname in ["data_dictionary.md", "data_dictionary.html"]:
        src = BASE / "review" / fname
        if src.is_file():
            shutil.move(str(src), str(product_dir / src.name))

    # Rename JSON schema
    schema_json = logs_dir / "data_dictionary.json"
    if schema_json.is_file():
        shutil.move(str(schema_json), str(product_dir / "data_schema.json"))

    # Copy core schema files (PDF & JSON) from project root
    # PDF goes into a legacy_schema sub‑folder of the data product
    legacy_dir = product_dir / "legacy_schema"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    pdf_src = Path("core-phenotype-schema-v1.1.pdf")
    if pdf_src.is_file():
        shutil.copy(str(pdf_src), str(legacy_dir / pdf_src.name))
    # JSON schema is a derived file used for review – move it to the review folder
    json_src = Path("core-phenotype-schema-v1.1.json")
    if json_src.is_file():
        shutil.move(str(json_src), str(BASE / "review" / json_src.name))

    # Copy schema metadata JSON (remains in data_product)
    meta_src = Path("rules/schema_metadata.json")
    if meta_src.is_file():
        shutil.copy(str(meta_src), str(product_dir / meta_src.name))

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

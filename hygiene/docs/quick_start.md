# Quick start

This guide walks a first‑time user through the *entire* hygiene workflow, from obtaining the repository to generating a share‑safe data product and inspecting the intermediate artefacts.

---

## 1️⃣ Clone & set up the environment
```bash
# Clone the repo
git clone https://github.com/IBDGC/fachal-2027-pheno.git
cd fachal-2027-pheno

# Create an isolated Python environment (recommended)
python -m venv .venv
source .venv/bin/activate

# Install the exact dependencies from the lock file (UV is the preferred installer)
uv pip install -r hygiene/uv.lock
# If you prefer classic pip, you can generate a requirements file once:
#   uv export --format=requirements > requirements.txt
#   pip install -r requirements.txt
```

---

## 2️⃣ Prepare your raw phenotype table
Place a CSV containing the *curated* phenotype data (produced by the **@curation** module) at the repository root and name it `current_curated_master_table_enriched_dedup_flagged.csv`.  The default configuration expects this exact filename, but you can also point the pipeline at a different file by editing `hygiene/config.py` (see the **Configuration** page).

---

## 3️⃣ Run the pipeline (basic mode)
```bash
# Run the core cleaning, dictionary, briefing and review‑packet steps
time python hygiene/run_all.py
```
The command executes scripts **02 → 03 → 04 → 06** in order.  All artefacts are written under `hygiene/hygiene_out/`.

---

## 4️⃣ Optional discovery & diagnostics (use after new data or rule changes)
```bash
# 1️⃣ Discover – runs the report and diagnostics before the core steps
python hygiene/run_all.py --discover

# 2️⃣ Review the suggested value‑maps (`rules/value_synonyms.csv`) and edit them as needed.
# 3️⃣ Run the core pipeline again (without `--discover`) to freeze the changes.
```
Running `--discover` generates:
- `value_map_suggestions.csv` – candidate normalisations.
- `hygiene_report.md` and `diagnostics.md` – detailed issue logs.
- A set of CSVs under `hygiene_out/` that you can inspect for sanity checks.

---

## 5️⃣ Release the share‑safe data product
```bash
# Build the final, share‑safe package and upload to Zenodo (see the Deployment guide)
python hygiene/run_all.py --release
```
This copies a curated subset of files into `hygiene_out/release/` and writes a `RELEASE.txt` with version hashes.  The release contains only de‑identified data; the identifier map (`id_map/`) is intentionally omitted.

---

## 6️⃣ Inspect the outputs
- **Human‑readable reports** – `hygiene_out/review/` (Markdown & HTML).
- **Share‑safe artefacts** – `hygiene_out/data_product/` (CSV, data dictionary, schema, README).
- **Logs & provenance** – `hygiene_out/logs/` (manifest JSONs, version info, open‑items).

You can open any Markdown file in a viewer or convert the HTML report (`packet.html`) to PDF for distribution.

---

## 7️⃣ Command‑line flags reference
| Flag | Effect |
|------|--------|
| `--discover` | Executes `01_hygiene_report.py` and `05_diagnostics.py` *before* the core steps. Use after new raw data or after editing rule files. |
| `--skip-review` | Skips the final review‑packet generation (script 06). Useful when you only need the data product. |
| `--release` | After a clean run, copies the share‑safe artefacts to `hygiene_out/release/` and writes provenance. |
| `--source <path>` | (Not currently exposed as a CLI flag; you can change `CFG.source_path` in `hygiene/config.py`.) |

---

## 8️⃣ Next‑step links
- **Full documentation hub:** [`hygiene/README.md`](../hygiene/README.md)
- **Rule‑file details:** [`hygiene/docs/rule_files.md`](rule_files.md)
- **Deployment & Zenodo:** [`hygiene/docs/zenodo_deployment.md`](zenodo_deployment.md)
- **Query the identifier map:** see the **Query‑ID‑Map** section below.

---

## Query‑ID‑Map (quick cheat‑sheet)
```
# Single GMID lookup
python scripts/query_id_map.py GM100-3361

# Multiple GMIDs, filtered by alias
python scripts/query_id_map.py GM100-3361,GM100-3936 --type alias

# Batch lookup from a file (one GMID per line)
python scripts/query_id_map.py @gmid_list.txt --output matches.csv

# Reverse lookup (find GMIDs for a given identifier value)
python scripts/query_id_map.py --reverse C828345-852698

# Show map statistics (counts per id_type, missing values, etc.)
python scripts/query_id_map.py --stats
```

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

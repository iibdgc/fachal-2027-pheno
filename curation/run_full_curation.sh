#!/usr/bin/env bash
set -euo pipefail

# ----------------------------------------------------------------------
# 1️⃣  Download the source master table from S3
# ----------------------------------------------------------------------
SRC="s3://fachal-2027-pheno/curation-pheno-source-fragments/current_curated_master_table_broad_id_harmonized.csv"
DEST_DIR="curation_tmp"
LOCAL_ORIG="${DEST_DIR}/current_curated_master_table_original.csv"

mkdir -p "${DEST_DIR}"

echo "Downloading source CSV from S3 …"
aws s3 cp "${SRC}" "${LOCAL_ORIG}" --region us-east-1
# Sync all source fragment directories (including redcap, international_center_sourced, legacy, etc.)
aws s3 sync "s3://fachal-2027-pheno/curation-pheno-source-fragments/" "pheno_source_fragments/" --region us-east-1
# Copy the three auxiliary text files to the repository root where filter_to_outstanding expects them
cp pheno_source_fragments/deprecate.txt . || true
cp pheno_source_fragments/redcap_linked.txt . || true
cp pheno_source_fragments/share_restricted_ids.txt . || true

# The best‑derivatives script expects a file named
#   current_curated_master_table_broad_id_harmonized.csv
# Provide that name as a copy of the original file.
cp "${LOCAL_ORIG}" "current_curated_master_table_broad_id_harmonized.csv"

# ----------------------------------------------------------------------
# 2️⃣  Run the three core curation pipelines (in order)
# ----------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "Running best_derivatives_sot_merge.py …"
python "${SCRIPT_DIR}/best_derivatives_sot_merge.py"
# best_derivatives already writes enriched SOT as current_curated_master_table_enriched.csv

echo "Running filter_to_outstanding.py …"
python "${SCRIPT_DIR}/filter_to_outstanding.py"

echo "Running merge_cid_redcap.py …"
python "${SCRIPT_DIR}/merge_cid_redcap.py"

# ----------------------------------------------------------------------
# 3️⃣  Produce a missingness summary (optional but useful)
# ----------------------------------------------------------------------
# This script reads the flagged CSV produced by filter_to_outstanding.py
# and writes a per‑investigator summary.

echo "Generating missingness summary …"
python "${SCRIPT_DIR}/summary_missingness.py"

# ----------------------------------------------------------------------
# 4️⃣  Upload the final flagged master table back to S3,
#     with backup if the content has changed.
# ----------------------------------------------------------------------
FINAL_S3="s3://fachal-2027-pheno/curation-output-intermediate/current_curated_master_table_enriched_dedup_flagged.csv"
BACKUP_PREFIX="s3://fachal-2027-pheno/curation-output-intermediate/backups"

# The final flagged file is written by filter_to_outstanding.py in the repo root.
FINAL_LOCAL="current_curated_master_table_enriched_dedup_flagged.csv"

# Compute checksums and decide whether we need to backup+upload
if aws s3 ls "${FINAL_S3}" --region us-east-1 > /dev/null 2>&1; then
    aws s3 cp "${FINAL_S3}" "${DEST_DIR}/existing.csv" --region us-east-1
    NEW_SUM=$(sha256sum "${FINAL_LOCAL}" | cut -d' ' -f1)
    OLD_SUM=$(sha256sum "${DEST_DIR}/existing.csv" | cut -d' ' -f1)
else
    NEW_SUM=$(sha256sum "${FINAL_LOCAL}" | cut -d' ' -f1)
    OLD_SUM="none"
fi

if [ "${NEW_SUM}" != "${OLD_SUM}" ]; then
    TIMESTAMP=$(date -u +"%Y%m%d-%H%M%S")
    if [ -f "${DEST_DIR}/existing.csv" ]; then
        echo "Backing up previous version …"
        aws s3 cp "${FINAL_S3}" "${BACKUP_PREFIX}/current_curated_master_table_enriched_dedup_flagged-${TIMESTAMP}.csv" \
            --region us-east-1
    fi
    echo "Uploading new curated master table …"
    aws s3 cp "${FINAL_LOCAL}" "${FINAL_S3}" --region us-east-1
    echo "Upload complete."
else
    echo "No changes detected; skipping upload."
fi

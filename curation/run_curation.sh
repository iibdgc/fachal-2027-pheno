#!/usr/bin/env bash
set -euo pipefail

# Directories and paths
SRC="s3://fachal-2027-pheno/curation-output-intermediate/current_curated_master_table_original.csv"
DEST_DIR="curation_tmp"
LOCAL_ORIG="$DEST_DIR/current_curated_master_table_original.csv"
LOCAL_OUT="$DEST_DIR/current_curated_master_table_enriched_dedup_flagged.csv"
S3_FINAL="s3://fachal-2027-pheno/curation-output-intermediate/current_curated_master_table_enriched_dedup_flagged.csv"
BACKUP_PREFIX="s3://fachal-2027-pheno/curation-output-intermediate/backups"

mkdir -p "$DEST_DIR"

# Pull source CSV from S3
aws s3 cp "$SRC" "$LOCAL_ORIG" --region us-east-1

# Run processing steps (assumes the Python scripts are in the repository root or this dir)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python "$SCRIPT_DIR/best_derivatives_sot_merge.py" "$LOCAL_ORIG" "$DEST_DIR/step1.csv"
python "$SCRIPT_DIR/filter_to_outstanding.py" "$DEST_DIR/step1.csv" "$DEST_DIR/step2.csv"
python "$SCRIPT_DIR/merge_cid_redcap.py" "$DEST_DIR/step2.csv" "$LOCAL_OUT"

# Compute checksums and decide whether to backup/upload
if aws s3 ls "$S3_FINAL" --region us-east-1 > /dev/null 2>&1; then
  aws s3 cp "$S3_FINAL" "$DEST_DIR/existing.csv" --region us-east-1
  NEW_SUM=$(sha256sum "$LOCAL_OUT" | cut -d' ' -f1)
  OLD_SUM=$(sha256sum "$DEST_DIR/existing.csv" | cut -d' ' -f1)
else
  NEW_SUM=$(sha256sum "$LOCAL_OUT" | cut -d' ' -f1)
  OLD_SUM="none"
fi

if [ "$NEW_SUM" != "$OLD_SUM" ]; then
  timestamp=$(date -u +"%Y%m%d-%H%M%S")
  if [ -f "$DEST_DIR/existing.csv" ]; then
    aws s3 cp "$S3_FINAL" "$BACKUP_PREFIX/current_curated_master_table_enriched_dedup_flagged-${timestamp}.csv" --region us-east-1
  fi
  aws s3 cp "$LOCAL_OUT" "$S3_FINAL" --region us-east-1
  echo "Uploaded new curated master table and created backup if needed."
else
  echo "No changes detected; skipping upload."
fi

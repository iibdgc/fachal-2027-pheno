import logging
import os
import sys
import traceback

import numpy as np
import pandas as pd

# ─────────────────────────────────────────────
# 0. LOGGING
# ─────────────────────────────────────────────
log_path = os.path.join(os.getcwd(), "run.log")
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(log_path, mode="w"),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger(__name__)

log.info(f"Python executable : {sys.executable}")
log.info(f"Working directory : {os.getcwd()}")
log.info(f"Log file          : {log_path}")
log.info(f"pandas version    : {pd.__version__}")
log.info(f"numpy version     : {np.__version__}")

# ─────────────────────────────────────────────
# 0b. OUTPUT DIRECTORY
# ─────────────────────────────────────────────
OUT_DIR = os.path.join(os.getcwd(), "missingness_reports")
log.info(f"Creating output directory: {OUT_DIR}")
try:
    os.makedirs(OUT_DIR, exist_ok=True)
    canary = os.path.join(OUT_DIR, "_write_test.txt")
    with open(canary, "w") as f:
        f.write("ok")
    os.remove(canary)
    log.info("Output directory write check passed.")
except Exception as e:
    log.error(f"Cannot create/write output directory: {e}")
    log.error(traceback.format_exc())
    sys.exit(1)


def save_csv(df, filename):
    path = os.path.join(OUT_DIR, filename)
    log.info(f"  Saving {filename} — shape: {df.shape}")
    try:
        df.to_csv(path, index=False)
        kb = os.path.getsize(path) / 1024
        log.info(f"  ✓ {filename} saved ({kb:.1f} KB) → {path}")
    except Exception as e:
        log.error(f"  ✗ Failed to save {filename}: {e}")
        log.error(traceback.format_exc())


# ─────────────────────────────────────────────
# 1. LOAD DATA
# ─────────────────────────────────────────────
log.info("─── Loading input files ───")

input_files = {
    "sot": "current_curated_master_table_original.csv",
    "core": "corepheno.3a6a0d55c889.csv",
    "pheno": "phenotype-v2_v2.csv",
}

for label, fname in input_files.items():
    full = os.path.join(os.getcwd(), fname)
    exists = os.path.isfile(full)
    kb = os.path.getsize(full) / 1024 if exists else 0
    log.info(f"  [{label}] {full} | exists={exists} | {kb:.1f} KB")
    if not exists:
        log.error(f"Input file not found: {full}")
        sys.exit(1)

try:
    sot = pd.read_csv(input_files["sot"], low_memory=False)
    core = pd.read_csv(input_files["core"], low_memory=False)
    pheno = pd.read_csv(input_files["pheno"], low_memory=False)
    log.info(f"  sot   shape: {sot.shape}")
    log.info(f"  core  shape: {core.shape}")
    log.info(f"  pheno shape: {pheno.shape}")
    log.info(f"  sot   columns: {sot.columns.tolist()}")
    log.info(f"  core  columns: {core.columns.tolist()}")
    log.info(f"  pheno columns: {pheno.columns.tolist()}")
except Exception as e:
    log.error(f"Failed to load input files: {e}")
    log.error(traceback.format_exc())
    sys.exit(1)

# ─────────────────────────────────────────────
# 2. NORMALIZE IDs  (keys only — originals preserved)
# ─────────────────────────────────────────────
# Temporary key columns are named  <col>__key  and are dropped before saving.
KEY_SUFFIX = "__key"

sot_id_cols = ["niddk_cid", "center_id", "center_alt_id", "subject_id_wes"]
core_id_cols = ["orig_sample_id", "center_sample_id"]
pheno_id_cols = ["consortium_id", "local_pedigree"]


def add_key_cols(df, cols, label):
    """Add lowercased/stripped key columns without touching the originals."""
    for col in cols:
        if col in df.columns:
            key_col = col + KEY_SUFFIX
            before_nulls = df[col].isna().sum()
            df[key_col] = df[col].astype(str).str.strip().str.lower()
            log.debug(
                f"  [{label}] added key col '{key_col}' | pre-null count: {before_nulls}"
            )
        else:
            log.warning(f"  [{label}] ID column '{col}' not found in dataframe")
    return df


log.info("─── Adding normalized key columns (originals unchanged) ───")
sot = add_key_cols(sot, sot_id_cols, "sot")
core = add_key_cols(core, core_id_cols, "core")
pheno = add_key_cols(pheno, pheno_id_cols, "pheno")

# Derive the key-column name lists used for matching
sot_key_cols = [c + KEY_SUFFIX for c in sot_id_cols if c in sot.columns]
core_key_cols = [c + KEY_SUFFIX for c in core_id_cols if c in core.columns]
pheno_key_cols = [c + KEY_SUFFIX for c in pheno_id_cols if c in pheno.columns]

# Log sample values for inspection (using key cols so log reflects what matching sees)
for col in sot_key_cols:
    if col in sot.columns:
        sample = sot[col].dropna().head(5).tolist()
        n_valid = (
            sot[col].apply(lambda x: str(x).strip() not in ("nan", "", "none")).sum()
        )
        log.info(f"  sot[{col}] — {n_valid} non-null | sample: {sample}")

for col in core_key_cols:
    if col in core.columns:
        sample = core[col].dropna().head(5).tolist()
        n_valid = (
            core[col].apply(lambda x: str(x).strip() not in ("nan", "", "none")).sum()
        )
        log.info(f"  core[{col}] — {n_valid} non-null | sample: {sample}")

for col in pheno_key_cols:
    if col in pheno.columns:
        sample = pheno[col].dropna().head(5).tolist()
        n_valid = (
            pheno[col].apply(lambda x: str(x).strip() not in ("nan", "", "none")).sum()
        )
        log.info(f"  pheno[{col}] — {n_valid} non-null | sample: {sample}")


# ─────────────────────────────────────────────
# 3. MISSINGNESS HELPERS
# ─────────────────────────────────────────────
def is_missing(val):
    return pd.isna(val) or str(val).strip() in ("", "nan", "None", "NaN")


def missingness_flat(df):
    # Exclude temporary key columns from missingness reports
    cols = [c for c in df.columns if not c.endswith(KEY_SUFFIX)]
    n = len(df)
    results = []
    for col in cols:
        n_missing = int(df[col].apply(is_missing).sum())
        pct = round((n_missing / n) * 100, 2) if n > 0 else np.nan
        results.append(
            {"field": col, "n_records": n, "n_missing": n_missing, "pct_missing": pct}
        )
    return pd.DataFrame(results)


def missingness_grouped(df, group_col):
    if group_col not in df.columns:
        log.warning(f"Column '{group_col}' not found — skipping grouped report.")
        return pd.DataFrame()
    # Exclude temporary key columns from missingness reports
    report_cols = [c for c in df.columns if not c.endswith(KEY_SUFFIX)]
    results = []
    for group_val, grp in df.groupby(group_col, dropna=False):
        n = len(grp)
        for col in report_cols:
            n_missing = int(grp[col].apply(is_missing).sum())
            pct = round((n_missing / n) * 100, 2) if n > 0 else np.nan
            results.append(
                {
                    group_col: group_val,
                    "field": col,
                    "n_records": n,
                    "n_missing": n_missing,
                    "pct_missing": pct,
                }
            )
    return pd.DataFrame(results)


def delta_flat(pre_df, post_df):
    if pre_df.empty or post_df.empty:
        log.warning("delta_flat: empty input — skipping.")
        return pd.DataFrame()
    merged = pre_df.merge(
        post_df, on=["field", "n_records"], suffixes=("_pre", "_post")
    )
    merged["delta_n_filled"] = merged["n_missing_pre"] - merged["n_missing_post"]
    merged["delta_pct_filled"] = merged["pct_missing_pre"] - merged["pct_missing_post"]
    return merged[
        [
            "field",
            "n_records",
            "n_missing_pre",
            "n_missing_post",
            "pct_missing_pre",
            "pct_missing_post",
            "delta_n_filled",
            "delta_pct_filled",
        ]
    ]


def delta_grouped(pre_df, post_df, group_col):
    if pre_df.empty or post_df.empty:
        log.warning(f"delta_grouped[{group_col}]: empty input — skipping.")
        return pd.DataFrame()
    merged = pre_df.merge(
        post_df, on=[group_col, "field", "n_records"], suffixes=("_pre", "_post")
    )
    merged["delta_n_filled"] = merged["n_missing_pre"] - merged["n_missing_post"]
    merged["delta_pct_filled"] = merged["pct_missing_pre"] - merged["pct_missing_post"]
    return merged[
        [
            group_col,
            "field",
            "n_records",
            "n_missing_pre",
            "n_missing_post",
            "pct_missing_pre",
            "pct_missing_post",
            "delta_n_filled",
            "delta_pct_filled",
        ]
    ]


# ─────────────────────────────────────────────
# 4. PRE-RUN METRICS
# ─────────────────────────────────────────────
log.info("─── PRE-RUN missingness ───")
pre_flat = missingness_flat(sot)
pre_by_inv = missingness_grouped(sot, "investigator")
pre_by_center = missingness_grouped(sot, "center")

save_csv(pre_flat, "PRE_missingness_flat.csv")
save_csv(pre_by_inv, "PRE_missingness_by_investigator.csv")
save_csv(pre_by_center, "PRE_missingness_by_center.csv")

log.info("\n── PRE-RUN: Missingness Flat ──\n" + pre_flat.to_string(index=False))
log.info(
    "\n── PRE-RUN: By Investigator (pivot) ──\n"
    + pre_by_inv.pivot_table(
        index="field", columns="investigator", values="pct_missing"
    ).to_string()
)
log.info(
    "\n── PRE-RUN: By Center (pivot) ──\n"
    + pre_by_center.pivot_table(
        index="field", columns="center", values="pct_missing"
    ).to_string()
)


# ─────────────────────────────────────────────
# 5. ALL-FOR-ALL FILL FUNCTION
# ─────────────────────────────────────────────
def fill_from_query_all_for_all(
    sot_df, query_df, sot_key_cols, query_key_cols, content_exclude_cols, query_label
):
    """
    Match rows using pre-built lowercased key columns (<col>__key).
    Original ID columns are never modified; only content columns are filled.
    """
    # Content columns: exclude all ID originals, key cols, and query-only IDs
    sot_content_cols = [
        c
        for c in sot_df.columns
        if c not in content_exclude_cols and not c.endswith(KEY_SUFFIX)
    ]
    query_content_cols = [
        c
        for c in query_df.columns
        if c not in content_exclude_cols and not c.endswith(KEY_SUFFIX)
    ]
    shared_cols = [c for c in sot_content_cols if c in query_content_cols]

    log.info(
        f"[{query_label}] All-for-all matching | "
        f"SOT key cols: {sot_key_cols} | Query key cols: {query_key_cols} | "
        f"Shared fillable cols: {len(shared_cols)}"
    )

    sot_to_query_idx = {}
    pair_match_counts = {}

    for sot_key in sot_key_cols:
        if sot_key not in sot_df.columns:
            log.warning(f"  [{query_label}] SOT key '{sot_key}' not found — skipping")
            continue
        for q_key in query_key_cols:
            if q_key not in query_df.columns:
                log.warning(
                    f"  [{query_label}] Query key '{q_key}' not found — skipping"
                )
                continue

            # Build lookup: normalized value -> query positional index
            q_lookup = {}
            for q_pos, q_val in enumerate(query_df[q_key]):
                if is_missing(q_val):
                    continue
                v = str(q_val).strip()  # already lowercased by add_key_cols
                if v not in q_lookup:
                    q_lookup[v] = q_pos

            new_matches = 0
            for sot_pos, sot_val in enumerate(sot_df[sot_key]):
                if is_missing(sot_val):
                    continue
                v = str(sot_val).strip()  # already lowercased
                if v in q_lookup and sot_pos not in sot_to_query_idx:
                    sot_to_query_idx[sot_pos] = q_lookup[v]
                    new_matches += 1

            pair_match_counts[f"{sot_key}<->{q_key}"] = new_matches
            log.info(
                f"  [{query_label}] {sot_key} <-> {q_key} : {new_matches} new matches"
            )

    total_matched = len(sot_to_query_idx)
    log.info(f"  [{query_label}] Total unique SOT records matched: {total_matched}")
    log.info(f"  [{query_label}] Match breakdown: {pair_match_counts}")

    if total_matched == 0:
        log.warning(
            f"  [{query_label}] No matches found — check ID value formats above"
        )
        return sot_df

    # Fill NA values in content columns only
    filled_counts = {col: 0 for col in shared_cols}
    query_arr = query_df[shared_cols].values

    for sot_pos, q_pos in sot_to_query_idx.items():
        for col_i, col in enumerate(shared_cols):
            sot_val = sot_df.iat[sot_pos, sot_df.columns.get_loc(col)]
            q_val = query_arr[q_pos, col_i]
            if is_missing(sot_val) and not is_missing(q_val):
                sot_df.iat[sot_pos, sot_df.columns.get_loc(col)] = q_val
                filled_counts[col] += 1

    filled_summary = {k: v for k, v in filled_counts.items() if v > 0}
    total_cells_filled = sum(filled_counts.values())
    log.info(f"  [{query_label}] Total cells filled: {total_cells_filled}")
    log.info(f"  [{query_label}] Per-field fill counts: {filled_summary}")

    return sot_df


# Exclude lists cover both original ID cols and their key counterparts
all_exclude = (
    sot_id_cols
    + core_id_cols
    + pheno_id_cols
    + sot_key_cols
    + core_key_cols
    + pheno_key_cols
)


# ─────────────────────────────────────────────
# 6. APPLY FILLS
# ─────────────────────────────────────────────
log.info("─── Applying fills: corepheno (all-for-all) ───")
sot = fill_from_query_all_for_all(
    sot,
    core,
    sot_key_cols=sot_key_cols,
    query_key_cols=core_key_cols,
    content_exclude_cols=all_exclude,
    query_label="corepheno",
)

log.info("─── Applying fills: phenotype-v2 (all-for-all) ───")
sot = fill_from_query_all_for_all(
    sot,
    pheno,
    sot_key_cols=sot_key_cols,
    query_key_cols=pheno_key_cols,
    content_exclude_cols=all_exclude,
    query_label="phenov2",
)


# ─────────────────────────────────────────────
# 7. SAVE ENRICHED SOT  (drop temporary key columns before writing)
# ─────────────────────────────────────────────
output_path = os.path.join(os.getcwd(), "current_curated_master_table_enriched.csv")
log.info(f"─── Saving enriched SOT → {output_path} ───")
try:
    key_cols_to_drop = [c for c in sot.columns if c.endswith(KEY_SUFFIX)]
    sot_out = sot.drop(columns=key_cols_to_drop)
    sot_out.to_csv(output_path, index=False)
    kb = os.path.getsize(output_path) / 1024
    log.info(f"Enriched SOT saved — shape: {sot_out.shape} | {kb:.1f} KB")
except Exception as e:
    log.error(f"Failed to save enriched SOT: {e}")
    log.error(traceback.format_exc())


# ─────────────────────────────────────────────
# 8. POST-RUN METRICS
# ─────────────────────────────────────────────
log.info("─── POST-RUN missingness ───")
post_flat = missingness_flat(sot)
post_by_inv = missingness_grouped(sot, "investigator")
post_by_center = missingness_grouped(sot, "center")

save_csv(post_flat, "POST_missingness_flat.csv")
save_csv(post_by_inv, "POST_missingness_by_investigator.csv")
save_csv(post_by_center, "POST_missingness_by_center.csv")

log.info("\n── POST-RUN: Missingness Flat ──\n" + post_flat.to_string(index=False))
log.info(
    "\n── POST-RUN: By Investigator (pivot) ──\n"
    + post_by_inv.pivot_table(
        index="field", columns="investigator", values="pct_missing"
    ).to_string()
)
log.info(
    "\n── POST-RUN: By Center (pivot) ──\n"
    + post_by_center.pivot_table(
        index="field", columns="center", values="pct_missing"
    ).to_string()
)


# ─────────────────────────────────────────────
# 9. DELTA REPORTS
# ─────────────────────────────────────────────
log.info("─── DELTA reports ───")
d_flat = delta_flat(pre_flat, post_flat)
d_inv = delta_grouped(pre_by_inv, post_by_inv, "investigator")
d_center = delta_grouped(pre_by_center, post_by_center, "center")

save_csv(d_flat, "DELTA_missingness_flat.csv")
save_csv(d_inv, "DELTA_missingness_by_investigator.csv")
save_csv(d_center, "DELTA_missingness_by_center.csv")

log.info("\n── DELTA: Flat ──\n" + d_flat.to_string(index=False))
log.info("\n── DELTA: By Investigator ──\n" + d_inv.to_string(index=False))
log.info("\n── DELTA: By Center ──\n" + d_center.to_string(index=False))


# ─────────────────────────────────────────────
# 10. FINAL DIRECTORY LISTING
# ─────────────────────────────────────────────
log.info("─── Final output directory listing ───")
try:
    files = os.listdir(OUT_DIR)
    if files:
        for f in sorted(files):
            fp = os.path.join(OUT_DIR, f)
            kb = os.path.getsize(fp) / 1024
            log.info(f"  {f} ({kb:.1f} KB)")
    else:
        log.warning(f"Output directory exists but is EMPTY: {OUT_DIR}")
except Exception as e:
    log.error(f"Could not list output directory: {e}")

log.info("─── Run complete ───")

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


def is_missing(val):
    return pd.isna(val) or str(val).strip() in ("", "nan", "None", "NaN")


# ─────────────────────────────────────────────
# 1. SOURCE CONFIG
# ─────────────────────────────────────────────
BASE_DIR = os.path.join(os.getcwd(), "pheno_source_fragments")
SOT_PATH = os.path.join(
    os.getcwd(), "current_curated_master_table_broad_id_harmonized.csv"
)

# Identifier columns that live directly on the SOT and may also appear
# (verbatim) on a source fragment. Any column here found in a given source is
# auto-added as a matching key against the corresponding SOT key — no need to
# repeat it per-source below.
BASE_ID_COLS = ["GMID", "niddk_cid", "center_id", "center_alt_id", "subject_id_wes"]

# QA / provenance / meta columns that must NEVER be pulled in from a source
# fragment, regardless of which file carries them. These are owned by the
# SOT curation process itself (flags, dedup bookkeeping, legacy dis_location/
# dis_extent free-text fields superseded by the dis_loc_* booleans, etc.) —
# derivative snapshots (miami/toronto) and template-derived exports
# (BROAD/Franchimont) can all carry stale copies of these, so the exclusion
# is applied globally rather than per-file.
#
# NOTE: this does NOT touch the granular dis_loc_* boolean columns
# (dis_loc_ileal, dis_loc_colorectal, dis_loc_left, dis_loc_extensive,
# dis_loc_proctitis, dis_loc_gi, dis_loc_jejunal, dis_loc_perianal) — those
# are ordinary shared content columns and are filled from every source,
# BROAD/Franchimont included, exactly as requested.
QA_META_EXCLUDE = [
    "flag",
    "dis_location",
    "dis_extent",
    "investigator_old",
    "smoking_ever",
    "is_duplicate",
    "duplicate_on",
    "share_restricted",
    "deprecate",
    "redcap_linked",
    "outstanding",
]

# The 8 boolean disease-location fields we specifically care about filling
# and want vocabulary-audited before merge.
DIS_LOC_COLS = [
    "dis_loc_ileal",
    "dis_loc_colorectal",
    "dis_loc_left",
    "dis_loc_extensive",
    "dis_loc_proctitis",
    "dis_loc_gi",
    "dis_loc_jejunal",
    "dis_loc_perianal",
]
EXPECTED_BOOL_VALUES = {"yes", "no"}

# label -> (relative path under BASE_DIR, extra id cols unique to this source,
# is this the montreal file needing special decode preprocessing)
SOURCES = [
    {
        "label": "risk",
        "path": "grc_sourced/RISK_static_fragment_FINAL.csv",
        "extra_id_cols": ["RSKID"],
        "montreal": False,
    },
    {
        "label": "miami",
        "path": "grc_sourced/current_curated_master_table_enriched_dedup_flagged_miami_completed_04202026.csv",
        "extra_id_cols": [],
        "montreal": False,
    },
    {
        "label": "toronto",
        "path": "grc_sourced/current_curated_master_table_enriched_dedup_toronto_INJECTEDV2_pw.csv",
        "extra_id_cols": ["FamilyID", "MemberID", "SIDMSH", "consortium_id"],
        "montreal": False,
    },
    {
        "label": "montreal",
        "path": "grc_sourced/montreal_PHENO_for_Chris_20260331.csv",
        "extra_id_cols": ["FID", "IID", "FID3", "IID3"],
        "montreal": True,
    },
    {
        "label": "broad_cd",
        "path": "international_center_sourced/BROAD_Louis_Edouard_CD.csv",
        "extra_id_cols": ["orig_sample_id"],
        "montreal": False,
    },
    {
        "label": "broad_uc",
        "path": "international_center_sourced/BROAD_Louis_Edouard_UC.csv",
        "extra_id_cols": ["orig_sample_id"],
        "montreal": False,
    },
    {
        "label": "franchimont_cd",
        "path": "international_center_sourced/Franchimont_CD_minimal_core_completed_FINAL.csv",
        "extra_id_cols": [],
        "montreal": False,
    },
    {
        "label": "franchimont_uc",
        "path": "international_center_sourced/Franchimont_UC_minimal_core_completed_FINAL.csv",
        "extra_id_cols": [],
        "montreal": False,
    },
    {
        "label": "corepheno",
        "path": "legacy/corepheno.3a6a0d55c889.csv",
        "extra_id_cols": ["orig_sample_id", "center_sample_id"],
        "montreal": False,
    },
    {
        "label": "phenov2",
        "path": "legacy/phenotype-v2_v2.csv",
        "extra_id_cols": ["consortium_id", "local_pedigree"],
        "montreal": False,
    },
]


# ─────────────────────────────────────────────
# 1b. MONTREAL CLASSIFICATION → BOOLEAN FLAG DECODER
# ─────────────────────────────────────────────
CD_LOC_MAP = {
    "L1": {"dis_loc_ileal": "Yes", "dis_loc_colorectal": "No"},
    "L2": {"dis_loc_ileal": "No", "dis_loc_colorectal": "Yes"},
    "L3": {"dis_loc_ileal": "Yes", "dis_loc_colorectal": "Yes"},
}
UC_EXT_MAP = {
    "E1": {"dis_loc_proctitis": "Yes", "dis_loc_left": "No", "dis_loc_extensive": "No"},
    "E2": {"dis_loc_proctitis": "No", "dis_loc_left": "Yes", "dis_loc_extensive": "No"},
    "E3": {"dis_loc_proctitis": "No", "dis_loc_left": "No", "dis_loc_extensive": "Yes"},
}
FLAG_COLS_DEFAULT_NO = [
    "dis_loc_colorectal",
    "dis_loc_extensive",
    "dis_loc_gi",
    "dis_loc_ileal",
    "dis_loc_jejunal",
    "dis_loc_left",
    "dis_loc_proctitis",
]

# Only the perianal flag needs renaming on the current file — sex/diag/diag_age/
# yob/race/review_yr/surgery/source already ship pre-aligned to sot's vocabulary.
MONTREAL_RENAME_MAP = {
    "perianal": "dis_loc_perianal",
}


def decode_montreal_row(behav_raw, loc_cd_raw, ext_uc_raw):
    out = {}
    if not is_missing(behav_raw):
        behav = str(behav_raw).strip().upper()
        has_p = behav.endswith("P")
        code = behav.rstrip("P") if has_p else behav
        out["dis_behavior"] = code
        if has_p:
            out["dis_loc_perianal"] = "Yes"
        if not is_missing(loc_cd_raw):
            loc_str = str(loc_cd_raw).strip().upper().replace(",", "+")
            for part in loc_str.split("+"):
                part = part.strip()
                if part in CD_LOC_MAP:
                    out.update(CD_LOC_MAP[part])
                if part == "L4":
                    out["dis_loc_gi"] = "Yes"
    elif not is_missing(ext_uc_raw):
        ext_str = str(ext_uc_raw).strip().upper()
        if ext_str in UC_EXT_MAP:
            out.update(UC_EXT_MAP[ext_str])
    return out


def preprocess_montreal(df, label="montreal"):
    df = df.copy()

    missing_rename_src = [c for c in MONTREAL_RENAME_MAP if c not in df.columns]
    if missing_rename_src:
        log.warning(
            f"[{label}] Rename map source column(s) not found in file: "
            f"{missing_rename_src} — check for header drift before proceeding."
        )

    log.info(f"[{label}] Renaming columns to sot vocabulary: {MONTREAL_RENAME_MAP}")
    df = df.rename(columns=MONTREAL_RENAME_MAP)

    if "dis_loc_perianal" not in df.columns:
        log.error(
            f"[{label}] 'dis_loc_perianal' still absent after rename — refusing to "
            f"default-fill, as that would silently overwrite real values. Fix the "
            f"rename map / source header before rerunning."
        )
        sys.exit(1)

    df["dis_behavior"] = np.nan
    for col in FLAG_COLS_DEFAULT_NO:
        df[col] = "No"

    n_cd, n_uc, n_unclassified = 0, 0, 0
    for idx, row in df.iterrows():
        decoded = decode_montreal_row(
            row.get("Dis_Behav_CD"), row.get("Dis_loc_CD"), row.get("Dis_Ext_UC")
        )
        if not decoded:
            n_unclassified += 1
            continue
        if "dis_behavior" in decoded:
            n_cd += 1
        else:
            n_uc += 1
        for k, v in decoded.items():
            df.at[idx, k] = v

    log.info(
        f"[{label}] Decoded {n_cd} CD rows, {n_uc} UC rows, "
        f"{n_unclassified} rows with no Dis_Behav_CD/Dis_Ext_UC value"
    )
    df = df.drop(columns=["Dis_loc_CD", "Dis_Behav_CD", "Dis_Ext_UC"], errors="ignore")
    return df


# ─────────────────────────────────────────────
# 1c. DIS_LOC_* VALUE VOCABULARY AUDIT
# ─────────────────────────────────────────────
def audit_dis_loc_vocab(df, label):
    """
    For each dis_loc_* column present in this source, record the distinct
    raw (non-missing) values and flag any that aren't already 'yes'/'no'.
    Runs BEFORE any fill, on the raw (post-rename/decode) source frame, so
    it reflects exactly what would be copied into the SOT verbatim.
    """
    rows = []
    for col in DIS_LOC_COLS:
        if col not in df.columns:
            continue
        non_missing = df[col][~df[col].apply(is_missing)]
        distinct_raw = sorted(non_missing.astype(str).str.strip().unique().tolist())
        distinct_norm = {v.lower() for v in distinct_raw}
        non_standard = sorted(distinct_norm - EXPECTED_BOOL_VALUES)
        rows.append(
            {
                "source": label,
                "field": col,
                "n_non_missing": int(len(non_missing)),
                "distinct_values": (
                    ", ".join(distinct_raw) if distinct_raw else "(none)"
                ),
                "non_standard_values": ", ".join(non_standard) if non_standard else "",
                "needs_review": bool(non_standard),
            }
        )
        if non_standard:
            log.warning(
                f"  [{label}] '{col}' has non-Yes/No values: {non_standard} "
                f"(would be copied verbatim into SOT as-is)"
            )
    return rows


# ─────────────────────────────────────────────
# 2. KEY-COLUMN HELPERS
# ─────────────────────────────────────────────
KEY_SUFFIX = "__key"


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


def log_key_samples(label, frame, key_cols):
    for col in key_cols:
        if col in frame.columns:
            sample = frame[col].dropna().head(5).tolist()
            n_valid = (
                frame[col]
                .apply(lambda x: str(x).strip() not in ("nan", "", "none"))
                .sum()
            )
            log.info(f"  {label}[{col}] — {n_valid} non-null | sample: {sample}")


# ─────────────────────────────────────────────
# 3. MISSINGNESS HELPERS
# ─────────────────────────────────────────────
def missingness_flat(df):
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
# 4. ALL-FOR-ALL FILL FUNCTION
# ─────────────────────────────────────────────
def fill_from_query_all_for_all(
    sot_df, query_df, sot_key_cols, query_key_cols, content_exclude_cols, query_label
):
    """
    Match rows using pre-built lowercased key columns (<col>__key).
    Multiple key cols on either side are treated as interchangeable aliases:
    a sot record matches if ANY sot key equals ANY query key value.
    Original ID columns are never modified; only content columns are filled.
    """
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

            q_lookup = {}
            for q_pos, q_val in enumerate(query_df[q_key]):
                if is_missing(q_val):
                    continue
                v = str(q_val).strip()
                if v not in q_lookup:
                    q_lookup[v] = q_pos

            new_matches = 0
            for sot_pos, sot_val in enumerate(sot_df[sot_key]):
                if is_missing(sot_val):
                    continue
                v = str(sot_val).strip()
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


# ─────────────────────────────────────────────
# 5. LOAD SOT
# ─────────────────────────────────────────────
log.info("─── Loading SOT ───")
if not os.path.isfile(SOT_PATH):
    log.error(f"SOT file not found: {SOT_PATH}")
    sys.exit(1)
sot = pd.read_csv(SOT_PATH, low_memory=False)
log.info(f"  sot shape: {sot.shape}")
log.info(f"  sot columns: {sot.columns.tolist()}")

sot_id_cols = [c for c in BASE_ID_COLS if c in sot.columns]
sot = add_key_cols(sot, sot_id_cols, "sot")
sot_key_cols = [c + KEY_SUFFIX for c in sot_id_cols]
log_key_samples("sot", sot, sot_key_cols)

if len(sot_id_cols) < len(BASE_ID_COLS):
    missing = [c for c in BASE_ID_COLS if c not in sot.columns]
    log.warning(f"  BASE_ID_COLS missing from sot: {missing}")

# Audit SOT's own dis_loc_* vocabulary too, as a baseline reference.
audit_rows = audit_dis_loc_vocab(sot, "sot")


# ─────────────────────────────────────────────
# 6. PRE-RUN METRICS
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
# 7. LOAD + KEY + AUDIT + FILL EACH SOURCE FRAGMENT
# ─────────────────────────────────────────────
log.info("─── Loading and merging all source fragments ───")

# Every id col (own + extra) across every source is collected here so the
# fill step never treats an identifier as fillable "content".
all_id_cols_seen = set(sot_id_cols) | set(sot_key_cols)

loaded_sources = []  # (label, df, key_cols) for logging/inspection after the run

for src in SOURCES:
    label = src["label"]
    full_path = os.path.join(BASE_DIR, src["path"])
    exists = os.path.isfile(full_path)
    kb = os.path.getsize(full_path) / 1024 if exists else 0
    log.info(f"  [{label}] {full_path} | exists={exists} | {kb:.1f} KB")
    if not exists:
        log.error(f"Source file not found: {full_path}")
        sys.exit(1)

    df = pd.read_csv(full_path, low_memory=False)
    log.info(f"  [{label}] raw shape: {df.shape} | columns: {df.columns.tolist()}")

    if src["montreal"]:
        df = preprocess_montreal(df, label=label)
        log.info(f"  [{label}] shape after montreal preprocessing: {df.shape}")

    # Vocabulary audit runs on the frame exactly as it will be read during
    # the fill step (post-rename/decode, pre-key) — reflects what would
    # actually be copied into the SOT verbatim.
    audit_rows.extend(audit_dis_loc_vocab(df, label))

    own_base_ids = [c for c in BASE_ID_COLS if c in df.columns]
    own_id_cols = own_base_ids + [c for c in src["extra_id_cols"] if c in df.columns]
    missing_extra = [c for c in src["extra_id_cols"] if c not in df.columns]
    if missing_extra:
        log.warning(f"  [{label}] configured extra id cols not found: {missing_extra}")

    df = add_key_cols(df, own_id_cols, label)
    query_key_cols = [c + KEY_SUFFIX for c in own_id_cols]
    log_key_samples(label, df, query_key_cols)

    all_id_cols_seen |= set(own_id_cols) | set(query_key_cols)
    loaded_sources.append((label, df, query_key_cols))

# ── Save + log the consolidated dis_loc_* vocabulary audit ──
audit_df = pd.DataFrame(audit_rows)
save_csv(audit_df, "AUDIT_dis_loc_value_vocab.csv")
log.info(
    "\n── AUDIT: dis_loc_* raw value vocabulary by source ──\n"
    + audit_df.to_string(index=False)
)

flagged = audit_df[audit_df["needs_review"]] if not audit_df.empty else pd.DataFrame()
if not flagged.empty:
    log.warning(
        f"─── AUDIT: {len(flagged)} source/field combination(s) contain non-Yes/No "
        f"values — review AUDIT_dis_loc_value_vocab.csv before trusting the fill. "
        f"Affected: {list(zip(flagged['source'], flagged['field']))}"
    )
else:
    log.info(
        "─── AUDIT: all dis_loc_* values across all sources are already Yes/No/missing ───"
    )

# Exclude list applied to every fill call: all identifiers (across every
# source) + all key columns + the global QA/meta protection list.
content_exclude_cols = list(all_id_cols_seen) + QA_META_EXCLUDE

for label, df, query_key_cols in loaded_sources:
    log.info(f"─── Applying fills: {label} (all-for-all, alias keys) ───")
    sot = fill_from_query_all_for_all(
        sot,
        df,
        sot_key_cols=sot_key_cols,
        query_key_cols=query_key_cols,
        content_exclude_cols=content_exclude_cols,
        query_label=label,
    )


# ─────────────────────────────────────────────
# 8. SAVE ENRICHED SOT  (drop temporary key columns before writing)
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
# 9. POST-RUN METRICS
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
# 10. DELTA REPORTS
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
# 11. FINAL DIRECTORY LISTING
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

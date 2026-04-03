import numpy as np
import pandas as pd


# ── Union-Find ────────────────────────────────────────────────────────────────
class UnionFind:
    def __init__(self):
        self.parent = {}

    def find(self, x):
        if x not in self.parent:
            self.parent[x] = x
        while self.parent[x] != x:
            self.parent[x] = self.parent.get(self.parent[x], self.parent[x])
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = (
                ra  # root assignment overridden later by representative logic
            )


# ── Load data ─────────────────────────────────────────────────────────────────
df = pd.read_csv("current_curated_master_table_enriched.csv", dtype=str)

id_cols = ["niddk_cid", "center_id", "center_alt_id"]

dis_loc_cols = [
    "dis_loc_colorectal",
    "dis_loc_extensive",
    "dis_loc_gi",
    "dis_loc_ileal",
    "dis_loc_jejunal",
    "dis_loc_left",
    "dis_loc_perianal",
    "dis_loc_proctitis",
]

NULL_VALS = {"", "NA", "nan", "none", "NaN", "None"}


def normalize_ids(series):
    s = series.str.strip()
    return s.where(~s.isin(NULL_VALS), other=np.nan)


for col in id_cols + ["GMID", "alias"] + dis_loc_cols:
    if col in df.columns:
        df[col] = normalize_ids(df[col])

# ── Compute missingness score (vectorized) ────────────────────────────────────
# Score = number of dis_loc_* fields that are non-null for each row
present_dis_loc_cols = [c for c in dis_loc_cols if c in df.columns]

df["_dis_loc_score"] = df[present_dis_loc_cols].notna().sum(axis=1).astype(int)

# Build a lookup: GMID -> (score, gmid) for tie-breaking
# Higher score = more complete = preferred representative
gmid_score = dict(zip(df["GMID"].fillna(""), df["_dis_loc_score"]))

# ── Build Union-Find ──────────────────────────────────────────────────────────
uf = UnionFind()

for gmid in df["GMID"].dropna():
    uf.find(gmid)

# Link GMID <-> aliases
alias_exploded = pd.DataFrame()
if "alias" in df.columns:
    alias_exploded = (
        df[["GMID", "alias"]]
        .dropna(subset=["alias"])
        .assign(alias=lambda x: x["alias"].str.split(":"))
        .explode("alias")
    )
    alias_exploded["alias"] = alias_exploded["alias"].str.strip()
    alias_exploded = alias_exploded[alias_exploded["alias"] != ""].copy()
    for gmid, alias_val in zip(alias_exploded["GMID"], alias_exploded["alias"]):
        if pd.notna(gmid):
            uf.union(gmid, alias_val)

# Link GMIDs sharing the same id_col value
for col in id_cols:
    if col not in df.columns:
        continue
    sub = df[["GMID", col]].dropna(subset=[col, "GMID"])
    grouped = sub.groupby(col)["GMID"].apply(list)
    for gmids in grouped:
        if len(gmids) > 1:
            root = gmids[0]
            for other in gmids[1:]:
                uf.union(root, other)

# ── Assign groups and elect representatives ───────────────────────────────────
gmid_set = set(df["GMID"].dropna())

# Collect all GMIDs per raw root
raw_root_to_gmids: dict[str, list[str]] = {}
for gmid in gmid_set:
    raw_root = uf.find(gmid)
    raw_root_to_gmids.setdefault(raw_root, []).append(gmid)

# For each group, elect the representative:
#   - highest _dis_loc_score wins
#   - ties broken by lexicographically smallest GMID
gmid_to_representative: dict[str, str] = {}
gmid_to_group_size: dict[str, int] = {}

for raw_root, gmids in raw_root_to_gmids.items():
    group_size = len(gmids)
    representative = max(
        gmids,
        key=lambda g: (gmid_score.get(g, 0), [-ord(c) for c in g]),
        # negate ord chars so lex-smallest wins on tie
    )
    # Simpler tie-break: sort descending by score, then ascending by gmid
    sorted_gmids = sorted(gmids, key=lambda g: (-gmid_score.get(g, 0), g))
    representative = sorted_gmids[0]
    for gmid in gmids:
        gmid_to_representative[gmid] = representative
        gmid_to_group_size[gmid] = group_size

# Map back to dataframe
df["duplicate_group_id"] = df["GMID"].map(gmid_to_representative)
df["_group_size"] = df["GMID"].map(gmid_to_group_size).fillna(1).astype(int)
df["is_duplicate"] = df["_group_size"] > 1
df["is_representative"] = df["GMID"] == df["duplicate_group_id"]
df.loc[~df["is_duplicate"], "is_representative"] = True

# Expose the score as a permanent column for transparency
df.rename(columns={"_dis_loc_score": "dis_loc_completeness"}, inplace=True)

# ── duplicate_on ──────────────────────────────────────────────────────────────
dup_flag_cols = []

for col in id_cols:
    flag_col = f"is_dup_{col}"
    if col in df.columns:
        df[flag_col] = df[col].notna() & df[col].duplicated(keep=False)
    else:
        df[flag_col] = False
    dup_flag_cols.append(flag_col)

if "alias" in df.columns and not alias_exploded.empty:
    alias_targets = set(alias_exploded["alias"].dropna())
    df["is_dup_alias"] = df["is_duplicate"] & (
        df["alias"].notna() | df["GMID"].isin(alias_targets)
    )
    dup_flag_cols.append("is_dup_alias")

col_labels = [c.replace("is_dup_", "") for c in dup_flag_cols]
flag_df = df[dup_flag_cols]


def build_dup_on(flag_row):
    return ", ".join(label for label, val in zip(col_labels, flag_row) if val)


df["duplicate_on"] = flag_df.apply(build_dup_on, axis=1)

df.drop(columns=["_group_size"], inplace=True)


# ── Helper functions ──────────────────────────────────────────────────────────
def load_id_set(filepath):
    with open(filepath, "r") as f:
        return set(line.strip() for line in f if line.strip())


def flag_from_gmid(df, id_set):
    return df["GMID"].isin(id_set)


def flag_from_id_cols(df, id_cols, id_set):
    mask = pd.Series(False, index=df.index)
    for col in id_cols:
        if col in df.columns:
            mask |= df[col].isin(id_set)
    return mask


# ── Supplemental flags ────────────────────────────────────────────────────────
try:
    df["share_restricted"] = flag_from_id_cols(
        df, id_cols, load_id_set("share_restricted_ids.txt")
    )
except FileNotFoundError:
    print("Warning: 'share_restricted_ids.txt' not found.")
    df["share_restricted"] = False

try:
    df["deprecate"] = flag_from_gmid(df, load_id_set("deprecate.txt"))
except FileNotFoundError:
    print("Warning: 'deprecate.txt' not found.")
    df["deprecate"] = False

try:
    df["redcap_linked"] = flag_from_id_cols(
        df, id_cols, load_id_set("redcap_linked.txt")
    )
except FileNotFoundError:
    print("Warning: 'redcap_linked.txt' not found.")
    df["redcap_linked"] = False

# ── Outstanding ───────────────────────────────────────────────────────────────
df["outstanding"] = (
    (df["affection"] != "Unaffected")
    & (df["control"] != "1")
    & (df["diag_yr"].isna() | (df["diag_yr"] == ""))
    & (df["jewish"] != "Yes")
    & (df["dis_location"].isna() | (df["dis_location"] == ""))
    & (df["dis_extent"].isna() | (df["dis_extent"] == ""))
    & (~df["is_duplicate"])
    & (~df["share_restricted"])
    & (~df["deprecate"])
    & (~df["redcap_linked"])
)

# ── Save ──────────────────────────────────────────────────────────────────────
df.to_csv("current_curated_master_table_enriched_dedup_flagged.csv", index=False)

# ── Summary ───────────────────────────────────────────────────────────────────
print(f"Total records         : {len(df)}")
print(f"Flagged duplicates    : {df['is_duplicate'].sum()}")
print(f"Representatives       : {df['is_representative'].sum()}")
print(f"Share-restricted      : {df['share_restricted'].sum()}")
print(f"Deprecate             : {df['deprecate'].sum()}")
print(f"REDCap linked         : {df['redcap_linked'].sum()}")
print(f"Outstanding           : {df['outstanding'].sum()}")
print(f"\nBreakdown by field:")
for col in dup_flag_cols:
    print(f"  {col.replace('is_dup_', '')}: {df[col].sum()} flagged rows")
print(f"\ndis_loc_completeness distribution (duplicate groups only):")
print(df[df["is_duplicate"]]["dis_loc_completeness"].value_counts().sort_index())

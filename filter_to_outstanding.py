import numpy as np
import pandas as pd


# ── Union-Find (Disjoint Set Union) ──────────────────────────────────────────
class UnionFind:
    def __init__(self):
        self.parent = {}

    def find(self, x):
        if x not in self.parent:
            self.parent[x] = x
        while self.parent[x] != x:
            self.parent[x] = self.parent.get(
                self.parent[x], self.parent[x]
            )  # path compression
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            # Smaller string becomes child for deterministic canonical ID
            if ra < rb:
                self.parent[rb] = ra
            else:
                self.parent[ra] = rb


# ── Load data ─────────────────────────────────────────────────────────────────
df = pd.read_csv("current_curated_master_table_enriched.csv", dtype=str)

id_cols = ["niddk_cid", "center_id", "center_alt_id"]

NULL_VALS = {"", "NA", "nan", "none", "NaN", "None"}


def normalize_ids(series):
    s = series.str.strip()
    return s.where(~s.isin(NULL_VALS), other=np.nan)


for col in id_cols + ["GMID", "alias"]:
    if col in df.columns:
        df[col] = normalize_ids(df[col])

# ── Build Union-Find from all linkage sources ─────────────────────────────────
uf = UnionFind()

# 1. Seed all GMIDs as nodes
for gmid in df["GMID"].dropna():
    uf.find(gmid)

# 2. Link GMID <-> each alias (vectorized split, then explode)
if "alias" in df.columns:
    alias_exploded = (
        df[["GMID", "alias"]]
        .dropna(subset=["alias"])
        .assign(alias=lambda x: x["alias"].str.split(":"))
        .explode("alias")
    )
    alias_exploded["alias"] = alias_exploded["alias"].str.strip()
    alias_exploded = alias_exploded[alias_exploded["alias"] != ""]
    for gmid, alias_val in zip(alias_exploded["GMID"], alias_exploded["alias"]):
        if pd.notna(gmid):
            uf.union(gmid, alias_val)

# 3. Link GMIDs that share the same id_col value
#    Build a dict: id_value -> list of GMIDs, then union each group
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

# ── Derive per-row duplicate fields ──────────────────────────────────────────
# Map each GMID to its canonical root
gmid_series = df["GMID"].dropna()
root_map = {gmid: uf.find(gmid) for gmid in gmid_series}

df["duplicate_group_id"] = df["GMID"].map(root_map)

# Count how many actual GMIDs share each root (only count real GMIDs, not alias nodes)
gmid_set = set(df["GMID"].dropna())
root_counts = {}
for gmid, root in root_map.items():
    if gmid in gmid_set:
        root_counts[root] = root_counts.get(root, 0) + 1

df["_group_size"] = df["duplicate_group_id"].map(root_counts).fillna(1).astype(int)
df["is_duplicate"] = df["_group_size"] > 1

# is_representative: one row per group — the row whose GMID is the canonical root
df["is_representative"] = df["GMID"] == df["duplicate_group_id"]
df.loc[~df["is_duplicate"], "is_representative"] = (
    True  # singletons are always representative
)

# ── duplicate_on: which field(s) triggered linkage ───────────────────────────
# Vectorized per-column duplicate flags
dup_flag_cols = []

for col in id_cols:
    flag_col = f"is_dup_{col}"
    if col in df.columns:
        df[flag_col] = df[col].notna() & df[col].duplicated(keep=False)
    else:
        df[flag_col] = False
    dup_flag_cols.append(flag_col)

# Alias flag: row is duplicate AND has a non-null alias or its GMID appears as someone else's alias
if "alias" in df.columns:
    alias_targets = set(alias_exploded["alias"].dropna())
    df["is_dup_alias"] = df["is_duplicate"] & (
        df["alias"].notna() | df["GMID"].isin(alias_targets)
    )
    dup_flag_cols.append("is_dup_alias")

# Build duplicate_on string — vectorized via numpy string ops on the flag frame
flag_df = df[dup_flag_cols]
col_labels = [c.replace("is_dup_", "") for c in dup_flag_cols]


def build_dup_on(flag_row):
    return ", ".join(label for label, val in zip(col_labels, flag_row) if val)


# Use apply only on the small flag frame (booleans only — much faster than full df)
df["duplicate_on"] = flag_df.apply(build_dup_on, axis=1)

# Drop temp column
df.drop(columns=["_group_size"], inplace=True)


# ── Helper functions ──────────────────────────────────────────────────────────
def load_id_set(filepath):
    with open(filepath, "r") as f:
        return set(line.strip() for line in f if line.strip())


def flag_from_gmid(df, id_set):
    return df["GMID"].isin(id_set)


def flag_from_id_cols(df, id_cols, id_set):
    # Vectorized: check each id_col independently, OR the results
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
print(f"Total records       : {len(df)}")
print(f"Flagged duplicates  : {df['is_duplicate'].sum()}")
print(f"Representatives     : {df['is_representative'].sum()}")
print(f"Share-restricted    : {df['share_restricted'].sum()}")
print(f"Deprecate           : {df['deprecate'].sum()}")
print(f"REDCap linked       : {df['redcap_linked'].sum()}")
print(f"Outstanding         : {df['outstanding'].sum()}")
print(f"\nBreakdown by field:")
for col in dup_flag_cols:
    print(f"  {col.replace('is_dup_', '')}: {df[col].sum()} flagged rows")

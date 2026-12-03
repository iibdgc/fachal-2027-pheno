"""05_diagnostics.py - INTERNAL evidence for owner questions. Names sources and IDs: never share."""
from collections import Counter
from itertools import combinations

import pandas as pd
from hygiene.checks import two_digit_yob
from hygiene.config import CFG
from hygiene.pipeline import Run, write_manifest
from hygiene.util import fmt_n, md_table

CFG.out_dir.mkdir(exist_ok=True)
run = Run.build()
raw, specs, clean, log, checks = run.raw, run.specs, run.clean, run.log, run.checks
PROV = [c for c in ("Cedars_mapping_source", "batch") if c in raw]
md = ["# Diagnostics (INTERNAL)\n"]
num = lambda c: pd.to_numeric(clean[c], errors="coerce") if c in clean else pd.Series(float("nan"), index=raw.index)

# 1. do problems concentrate in particular sources?
trivial = {"sentinel_code", "null_token", "blank_to_null", "unknown_to_null"}
ev = [log.loc[log.action.isin(["quarantine", "null", "flag"]) & ~log.rule.isin(trivial), ["row", "field", "rule"]]]
for name, c in checks.items():
    m = c["mask"]
    ev.append(pd.DataFrame({"row": m[m].index, "field": "(cross-field)", "rule": name}))
ev = pd.concat(ev, ignore_index=True)
cols = ["provenance", "field", "rule", "n", "n_sources", "top_source", "top_n", "top_pct"]
rows = []
for p in PROV:
    e = ev.assign(source=raw[p].fillna("(blank)").reindex(ev.row).values)
    for (f, rule), g in e.groupby(["field", "rule"]):
        if len(g) < CFG.issue_group_min:
            continue
        vc = g.source.value_counts()
        rows.append(dict(provenance=p, field=f, rule=rule, n=len(g), n_sources=len(vc), top_source=vc.index[0],
                         top_n=int(vc.iloc[0]), top_pct=round(100 * vc.iloc[0] / len(g), 1)))
prov = pd.DataFrame(rows, columns=cols).sort_values(["provenance", "n"], ascending=[True, False])
prov.to_csv(CFG.out_dir / "issues_by_source.csv", index=False)
md += ["## 1. Issue concentration by source",
       "top_pct near 100 with a single top_source suggests a source-specific mapping bug.\n", md_table(prov.head(40))]

# 2. rows with many quarantined fields + co-occurring field pairs
q = log[log.action == "quarantine"]
per_row = q.groupby("row")["field"].agg(lambda s: sorted(set(s)))
multi = per_row[per_row.map(len) >= CFG.suspect_quarantine_min]
pairs = Counter(p_ for fl in per_row for p_ in combinations(fl, 2))
md += ["\n## 2. Fields quarantined together in the same row (top 15)\n",
       md_table(pd.DataFrame([dict(field_a=a, field_b=b, rows_both=fmt_n(n)) for (a, b), n in pairs.most_common(15)]))]
sus = pd.DataFrame({"row": multi.index, "source_line": multi.index + 2, "fields": multi.map(";".join).values})
if "GMID" in raw:
    sus.insert(1, "record_id", raw["GMID"].reindex(multi.index).values)
for p in PROV:
    sus[p] = raw[p].reindex(multi.index).values
sus.to_csv(CFG.out_dir / "suspect_shifted_rows.csv", index=False)
md.append(f"\nRows with 3 or more quarantined fields: **{fmt_n(len(multi))}** (see suspect_shifted_rows.csv)\n")
if "suspected_column_shift" in checks:
    md.append(f"Rows flagged `suspected_column_shift`: **{fmt_n(checks['suspected_column_shift']['mask'].sum())}**\n")

# 3. two-digit yob: year (19yy) or age?
md.append("## 3. Two-digit yob (99 excluded: missing code)\n")
tw = two_digit_yob(raw)
if tw.empty:
    md.append("None found.\n")
else:
    two = tw[tw >= CFG.two_digit_yob_min]  # the window the cleaner would expand
    share = ""
    if "Cedars_mapping_source" in raw:
        src = raw.loc[tw.index, "Cedars_mapping_source"].fillna("(blank)").value_counts()
        share = f"; {src.iloc[0] / len(tw):.0%} from one source"
    md.append(f"{fmt_n(len(tw))} values: {fmt_n(len(two))} in 20-98 (expansion window), {fmt_n(len(tw) - len(two))} below 20{share}. "
              f"Range of the window: {two.min() if len(two) else 'n/a'}-{two.max() if len(two) else 'n/a'}.\n")
    if len(two):
        dy, da, ry = num("diag_yr"), num("diag_age"), num("review_yr")
        ref = (dy - da).reindex(two.index)
        ok = ref.notna()
        if ok.any():
            agree = ((1900 + two[ok]) - ref[ok]).abs() <= 1
            md.append(f"(a) vs diag_yr - diag_age: {fmt_n(ok.sum())} comparable, agreement **{agree.mean():.0%}**\n")
        else:
            md.append("(a) vs diag_yr - diag_age: no comparable rows\n")
        if "duplicate_group_id" in raw:
            ry_ = pd.to_numeric(raw["yob"], errors="coerce").where(lambda s: s.between(CFG.year_lo, CFG.current_year))
            refg = ry_.groupby(raw["duplicate_group_id"]).first()
            cand = pd.DataFrame({"g": raw["duplicate_group_id"].reindex(two.index), "c": 1900 + two})
            cand["ref"] = cand["g"].map(refg)
            cand = cand.dropna()
            if len(cand):
                md.append(f"(b) vs 4-digit yob in other rows of the same duplicate group: {fmt_n(len(cand))} comparable, "
                          f"exact agreement **{(cand.c == cand.ref).mean():.0%}**\n")
            else:
                md.append("(b) vs other rows of the same duplicate group: no comparable rows\n")
        yr_read = 1900 + two
        comp = dy.reindex(two.index).notna() | ry.reindex(two.index).notna()
        imp = (yr_read > dy.reindex(two.index)) | (yr_read > ry.reindex(two.index))
        md.append(f"(c) reading as a year implies birth after diag_yr or review_yr: **{fmt_n((imp & comp).sum())}** of {fmt_n(comp.sum())} comparable rows "
                  "(a high share argues against the year reading).\n")
        md.append("Set two_digit_yob_to_19xx=True if (a) or (b) is >= 90% and (c) is near zero, or if nothing is comparable and the owner confirms.\n")

# 4. repeated identifiers: do repeats span dedup groups / centers? conflicting demographics?
has_grp = "duplicate_group_id" in raw
idr = []
for c in [c for c, s in specs.items() if s.kind == "identifier"]:
    g = raw[raw[c].notna()]
    rep = g[g.duplicated(c, keep=False)]
    if rep.empty:
        continue
    row = dict(field=c, repeated_values=fmt_n(rep[c].nunique()))
    if has_grp:
        ng = rep.groupby(c)["duplicate_group_id"].nunique()
        row["spanning_2plus_dup_groups"] = fmt_n((ng > 1).sum())
        row["no_group_id_at_all"] = fmt_n((ng == 0).sum())
    cl = clean.loc[rep.index]
    row["conflicting_sex"] = fmt_n((cl.groupby(rep[c])["sex"].nunique() > 1).sum())
    row["conflicting_yob"] = fmt_n((cl.groupby(rep[c])["yob"].nunique() > 1).sum())
    if c in ("center_id", "center_alt_id") and "center" in clean:
        row["spanning_2plus_centers"] = fmt_n((cl.groupby(rep[c])["center"].nunique() > 1).sum())
    idr.append(row)
md += ["## 4. Repeated identifiers\n",
       "spanning_2plus_dup_groups = dedup keys do not cover this ID (or the ID is reused). "
       "spanning_2plus_centers = the ID is only unique within a center, so dedup on it alone can merge different people.\n",
       md_table(pd.DataFrame(idr).fillna(""))]

# 5. rows with no GMID
if "GMID" in raw:
    nog = raw[raw["GMID"].isna()]
    md.append(f"## 5. Rows without GMID: {fmt_n(len(nog))}\n")
    for c in ("Cedars_mapping_source", "batch", "flag", "deprecate", "is_duplicate", "share_restricted"):
        if c in raw:
            md += [f"`{c}`", md_table(nog[c].fillna("(blank)").value_counts().head(6).rename("rows")
                                     .map(fmt_n).rename_axis(c).reset_index())]
    if len(nog) and "Cedars_orig_sample_id" in raw:
        k = nog["Cedars_orig_sample_id"].dropna()
        known = set(raw.loc[raw["GMID"].notna(), "Cedars_orig_sample_id"].dropna())
        md.append(f"`Cedars_orig_sample_id` is filled on {fmt_n(len(k))} no-GMID rows; "
                  f"{fmt_n(k.isin(known).sum())} of them also appear on a row that has a GMID (likely duplicates).\n")
    if len(nog):
        fr = pd.DataFrame({"pct_filled_no_gmid": (100 * nog.notna().mean()).round(1),
                           "pct_filled_others": (100 * raw.drop(nog.index).notna().mean()).round(1)})
        fr["diff"] = (fr["pct_filled_no_gmid"] - fr["pct_filled_others"]).round(1)
        fr = fr[fr["diff"].abs() >= CFG.fill_rate_diff_pct].sort_values("diff").rename_axis("field").reset_index()
        md += [f"### Fill-rate differences, no-GMID rows vs the rest (|diff| >= {CFG.fill_rate_diff_pct} points)\n", md_table(fr)]

# 6. raw samples behind the concentrated cross-field checks
CHECK_COLS = {
    "smoking_start_year_before_birth": ["yob", "smoking_start", "smoking_stop"],
    "control_but_case_diagnosis": ["control", "diag", "affection"],
    "diag_age_inconsistent_with_yob_and_diag_yr": ["yob", "diag_yr", "diag_age"],
    "surgery_no_but_year_present": ["surgery", "surgery_yr", "surgery_acute", "surgery_chronic"],
    "surgery_before_diagnosis": ["diag_yr", "surgery_yr"],
}
samples = []
for name, cols_ in CHECK_COLS.items():
    if name not in checks:
        continue
    m = checks[name]["mask"]
    idx = m[m].index
    if not len(idx):
        continue
    pick = pd.Series(idx).sample(min(10, len(idx)), random_state=1).values
    s_ = raw.loc[pick, [c for c in ["GMID", *PROV, *cols_] if c in raw]].copy()
    s_.insert(0, "check", name)
    s_.insert(1, "source_line", pick + 2)
    samples.append(s_)
if samples:
    pd.concat(samples).to_csv(CFG.out_dir / "check_samples.csv", index=False)
md.append("## 6. Raw samples per check: see check_samples.csv\n")

(CFG.out_dir / "diagnostics.md").write_text("\n".join(md), encoding="utf-8")
write_manifest("05_diagnostics", __file__, extra=dict(rows=len(raw)))
print("Wrote diagnostics.md, issues_by_source.csv, suspect_shifted_rows.csv, check_samples.csv")

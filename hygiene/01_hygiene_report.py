"""01_hygiene_report.py - what is wrong with the source and what the cleaner did about it."""

from datetime import date

import numpy as np
import pandas as pd
from hygiene.cleaning import RULES
from hygiene.config import CFG
from hygiene.pipeline import Run, out, sha12, write_manifest, write_md
from hygiene.util import fmt_n, md_table

CFG.out_dir.mkdir(exist_ok=True)
run = Run.build()
raw, specs, clean, log, clusters, checks = (
    run.raw,
    run.specs,
    run.clean,
    run.log,
    run.clusters,
    run.checks,
)
deferred = run.deferred
live = lambda c: c not in deferred
SEV = {"high": 0, "medium": 1, "low": 2, "info": 3}
nonmiss = raw.notna().sum()

# ---- issue catalog (field x rule)
issues = []
if not log.empty:
    for (f, rule, act), g in log.groupby(["field", "rule", "action"]):
        sev, title, remedy = RULES[rule]
        ex = ""
        if specs[f].kind != "identifier" and not (
            CFG.share_safe and specs[f].hide_values
        ):
            vc = g["old"].value_counts()
            if CFG.share_safe:
                vc = vc[vc >= CFG.k_share]
            ex = "; ".join(repr(x) for x in vc.index[:4])
        issues.append(
            dict(
                severity=sev,
                field=f,
                rule=rule,
                issue=title,
                action=act,
                n_rows=len(g),
                pct_of_nonmissing=round(100 * len(g) / max(nonmiss[f], 1), 1),
                examples=ex,
                remedy=remedy,
            )
        )
for name, c in checks.items():
    issues.append(
        dict(
            severity=c["severity"],
            field="(cross-field)",
            rule=name,
            issue=c["description"],
            action="flag_only",
            n_rows=int(c["mask"].sum()),
            pct_of_nonmissing=round(100 * c["mask"].mean(), 1),
            examples="",
            remedy="Flagged in row_qc_flags.csv; needs source-record review",
        )
    )
iss = pd.DataFrame(issues)
if not iss.empty:
    iss["status"] = np.where(iss.field.isin(deferred), "deferred", "active")
    iss["_s"] = iss.severity.map(SEV)
    iss = (
        iss[iss.n_rows > 0]
        .sort_values(["_s", "n_rows"], ascending=[True, False])
        .drop(columns="_s")
    )
act = iss[iss.status == "active"] if not iss.empty else iss
dfr = iss[iss.status == "deferred"] if not iss.empty else iss


def masked(d):
    d = d.copy()
    if not d.empty:
        d["n_rows"] = d["n_rows"].map(fmt_n)
    return d


iss_out, act_out, dfr_out = masked(iss), masked(act), masked(dfr)
iss_out.to_csv(out("machine", "hygiene_issues.csv"), index=False)
pd.DataFrame(
    [dict(rule=k, severity=v[0], meaning=v[1], remedy=v[2]) for k, v in RULES.items()]
).to_csv(out("machine", "rule_legend.csv"), index=False)

# ---- field scorecard
LEVEL_KINDS = ("category", "group_key", "binary", "bool_text")
rows = []
for c in raw.columns:
    lg = log[log.field == c] if not log.empty else log
    lv = (
        f"{raw[c].nunique()} -> {clean[c].nunique()}"
        if specs[c].kind in LEVEL_KINDS
        else ""
    )
    rows.append(
        dict(
            field=c,
            role=specs[c].kind,
            status="deferred" if c in deferred else "",
            missing_raw_pct=round(100 * raw[c].isna().mean(), 1),
            missing_after_pct=round(100 * clean[c].isna().mean(), 1),
            auto_fixed=int(lg.action.isin(["normalize", "convert"]).sum()),
            emptied=int((lg.action == "null").sum()),
            quarantined=int((lg.action == "quarantine").sum()),
            flagged=int((lg.action == "flag").sum()),
            levels_raw_to_clean=lv,
            top_issue=lg.rule.value_counts().idxmax() if len(lg) else "",
        )
    )
sc = pd.DataFrame(rows)
sc["_w"] = sc.quarantined * 3 + sc.flagged * 2 + sc.emptied
sc = sc.sort_values("_w", ascending=False).drop(columns="_w")
for c in ("auto_fixed", "emptied", "quarantined", "flagged"):
    sc[c] = sc[c].map(fmt_n)

# ---- variant clusters + editable mapping suggestions
sug_out = pd.DataFrame()
if not clusters.empty:
    sug = clusters[
        (clusters.n_variants > 1) | (clusters.variant != clusters.canonical)
    ].copy()
    sug = sug.rename(
        columns={"variant": "raw_value", "canonical": "suggested_canonical"}
    )
    sug["approved_canonical"] = ""
    sug = sug[
        [
            "field",
            "raw_value",
            "n_rows",
            "suggested_canonical",
            "basis",
            "approved_canonical",
        ]
    ]
    sug_out = sug.copy()
    sug_out["n_rows"] = sug_out["n_rows"].map(fmt_n)
    sug_out.to_csv(out("review", "value_map_suggestions.csv"), index=False)  # lists hidden values

# ---- identifier integrity
idr = []
for c in [c for c in raw.columns if specs[c].kind == "identifier"]:
    vc = raw[c].dropna().value_counts()
    d = vc[vc > 1]
    idr.append(
        dict(
            field=c,
            missing=fmt_n(raw[c].isna().sum()),
            unique=raw[c].nunique(),
            ids_repeated=fmt_n(len(d)),
            rows_in_repeats=fmt_n(d.sum()),
        )
    )
full_dupes = int(raw.duplicated().sum())

# ---- decisions for data owners (auto-derived; deferred fields skipped)
dec = []
unc = [c for c, s in specs.items() if not s.classified and live(c)]
if unc:
    dec.append(
        f"**Unclassified fields** (auto-typed by cardinality): {', '.join(f'`{c}`' for c in unc)}. Add them to `field_registry.csv`."
    )
if run.absent:
    dec.append(
        f"**Registry rows with no matching column:** {', '.join(f'`{c}`' for c in run.absent)}. Remove or rename them."
    )
if (
    "suspected_column_shift" in checks
    and checks["suspected_column_shift"]["mask"].any()
):
    m = checks["suspected_column_shift"]["mask"]
    top = ""
    if "batch" in raw and not CFG.share_safe:
        src = raw.loc[m, "batch"].fillna("(blank)").value_counts()
        top = f"; top batch `{src.index[0]}` ({src.iloc[0] / m.sum():.0%})"
    dec.append(
        f"**{fmt_n(m.sum())} rows look column-shifted**{top}. Fix the source mapping and rebuild. "
        "Until then treat their phenotype fields as unreliable (see `exclude_column_shift` in `analysis_flags.csv`)."
    )
if "GMID" in raw and raw["GMID"].isna().any():
    dec.append(
        f"**{fmt_n(raw['GMID'].isna().sum())} rows have no `GMID`.** Kept in the analysis set "
        "(decision 1a, 2026-10-01). The ones likely duplicating a GMID row are marked "
        "`no_gmid_duplicate_of_row_with_gmid` in `analysis_flags.csv`."
    )

for c in [
    c for c in raw.columns if raw[c].notna().any() and clean[c].isna().all() and live(c)
]:
    dec.append(
        f"**`{c}`** is 100% empty after cleaning (was {raw[c].notna().sum():,} non-blank cells). Fix the upstream export or re-derive it."
    )
if not log.empty:
    for f_, n_ in log[log.rule == "compound_value"].field.value_counts().items():
        if live(f_):
            dec.append(
                f"**`{f_}`** has {fmt_n(n_)} multi-value cells. Split, choose a primary, or create a multi-value table."
            )
    for f_, n_ in log[log.rule == "placeholder_value"].field.value_counts().items():
        if live(f_):
            dec.append(
                f"**`{f_}`** has {fmt_n(n_)} placeholder cells. Fix the upstream export."
            )
for c in sorted(c for c, s in specs.items() if s.kind == "derived" and live(c)):
    dec.append(
        f"**`{c}`** is derived upstream and goes stale after cleaning. Recompute or drop it."
    )
dec.append(
    f"**'Unknown' policy (`unknown_policy = {CFG.unknown_policy!r}`):** "
    + (
        "Unknown-like labels are emptied. Set to 'level' to keep 'Unknown' as an explicit category."
        if CFG.unknown_policy == "null"
        else "Unknown-like labels are unified as `Unknown` and kept as a level."
    )
)
dec.append(
    "**`value_map_suggestions.csv`:** review the auto-merges. Fill `approved_canonical` and save as `value_maps_approved.csv`."
)

# ---- assemble markdown
n_sev = act.groupby("severity").n_rows.sum().to_dict() if not act.empty else {}
src_line = (
    f"Source hash: `{sha12(CFG.source_path)}`"
    if CFG.share_safe
    else f"Source: `{CFG.source_path}`"
)
mode = (
    f"SHARE-SAFE (counts < {CFG.k_share} masked)"
    if CFG.share_safe
    else "INTERNAL (unmasked)"
)
md = [
    "# Hygiene Report (technical)\n",
    f"- {src_line}  \n- Rows: {len(raw):,}  Columns: {raw.shape[1]}  \n- Generated: {date.today()}  \n- Mode: {mode}  "
    f"\n- Deferred fields (excluded from summary): {', '.join(f'`{c}`' for c in sorted(deferred)) or 'none'}\n",
    "## 1. Executive summary (active fields only)\n",
    md_table(
        pd.DataFrame(
            [
                dict(
                    severity=s,
                    distinct_issues=(
                        int((act.severity == s).sum()) if not act.empty else 0
                    ),
                    cells_affected=fmt_n(n_sev.get(s, 0)),
                )
                for s in ("high", "medium", "low")
            ]
        )
    ),
    f"Exact duplicate rows in the source: **{full_dupes}**.\n",
    "### Top 15 issues\n",
    (
        md_table(
            act_out.head(15)[
                ["severity", "field", "rule", "issue", "action", "n_rows", "examples"]
            ]
        )
        if not act_out.empty
        else "_none_"
    ),
    "\n## 2. Decisions needed from data owners\n",
    "\n".join(f"- {d}" for d in dec),
    "\n## 2b. Deferred fields (not reviewed now)\n",
    (
        md_table(dfr_out[["field", "rule", "action", "n_rows"]])
        if not dfr_out.empty
        else "_none_"
    ),
    "\n## 3. Field scorecard (worst first)\n",
    md_table(sc),
    "\n## 4. Category variants that will be merged (first 40; full list in value_map_suggestions.csv)\n",
    md_table(sug_out.head(40)) if not sug_out.empty else "_none_",
    "\n## 5. Identifier integrity\n",
    md_table(pd.DataFrame(idr)),
    "\nAll issues: `hygiene_issues.csv`. Rule meanings: `rule_legend.csv`.\n",
]
# Build combined executive summary including what-changed
from hygiene.review import what_changed_md
# Append What changed section (without its own top heading)
what_md_full = what_changed_md(run)
what_lines = what_md_full.splitlines()
# Remove first heading line if present
if what_lines and what_lines[0].startswith("#"):
    what_lines = what_lines[1:]
# Insert a subheading for the merged section
md.append("\n## What changed – effect of the rules\n")
md.extend(what_lines)
# Write full technical hygiene report
write_md(out("review", "technical_hygiene_report.md"), "\n".join(md))
# Also write executive summary (same content) for review
# Instead of a separate executive summary, write the combined hygiene report
write_md(out("review", "hygiene_report.md"), "\n".join(md))
write_manifest("01_hygiene_report", __file__, extra=dict(rows=len(raw)))
print("Wrote review/executive_summary.md, machine/hygiene_issues.csv, machine/rule_legend.csv, "
      "review/value_map_suggestions.csv")

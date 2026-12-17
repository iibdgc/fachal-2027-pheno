"""03_build_data_dictionary.py - dictionary from the registry plus observed (cleaned) data."""
import json
from datetime import date
from pathlib import Path

import pandas as pd
from hygiene.config import CFG
from hygiene.pipeline import Run, out, write_manifest, write_md
from hygiene.util import fmt_n, highlight_todos, md_table

CFG.out_dir.mkdir(exist_ok=True)
run = Run.build()
df, specs, log = run.clean, run.specs, run.log

TYPE = {"identifier": "string", "group_key": "string (category)", "category": "string (category)",
        "binary": "integer (0/1)", "bool_text": "boolean (True/False text)", "pipeline_text": "string",
        "year": "integer (YYYY)", "age": "integer (years)", "count": "integer", "free_text": "string", "derived": "string"}


def domain(sp, s):
    k = sp.kind
    if k == "binary":
        return "0 = No; 1 = Yes"
    if k == "bool_text":
        return "True; False"
    if k == "year":
        return f"{CFG.year_lo}-{CFG.current_year}"
    if k in ("age", "count"):
        return f"{sp.min_value}-{sp.max_value}"
    if k in ("category", "group_key"):
        vc = s.value_counts()
        if CFG.share_safe and sp.hide_values:
            return f"{len(vc)} levels (hidden in share-safe mode)"
        if len(vc) > CFG.max_vocab_levels:
            return f"{len(vc)} levels (see controlled_vocabularies.csv)"
        shown = vc[vc >= CFG.k_share].index if CFG.share_safe else vc.index
        hid = len(vc) - len(shown)
        return "; ".join(map(str, shown)) + (f"; (+{hid} rare levels omitted)" if hid else "")
    if k == "identifier":
        return "Row key, unique where present" if sp.name == "GMID" else "Cross-reference ID; repeats allowed"
    if k == "free_text":
        return "Free text; trimmed only"
    if k == "pipeline_text":
        return "Pipeline-generated; may be multi-value"
    if k == "derived":
        return "Derived upstream; recompute or drop"
    return ""


def status_of(c):
    base = "EMPTY after cleaning: needs upstream fix" if df[c].isna().all() else "active"
    return f"deferred (may be pruned); {base}" if specs[c].deferred else base


rows, vocab = [], []
for c in df.columns:
    sp, s = specs[c], df[c].dropna()
    if sp.kind in ("category", "group_key", "binary", "bool_text"):
        if not (CFG.share_safe and sp.hide_values):
            vc_ = s.value_counts()
            keep = vc_[vc_ >= CFG.k_share].index if CFG.share_safe else vc_.index
            vocab += [dict(field=c, value=v) for v in sorted(keep, key=lambda x: str(x))]
    fixed = log[log.field == c].rule.value_counts().to_dict() if len(log) else {}
    numeric = sp.kind in ("year", "age", "count") and len(s)
    desc = sp.description.replace("{CONTROL}", CFG.control_means_control)
    rows.append(dict(
        field=c,
        description=desc or "TODO: owner to define",

        role=sp.kind,
        data_type=TYPE.get(sp.kind, "string"),
        allowed_values_or_range=domain(sp, s),
        missing_policy="Empty cell only. Legacy codes removed: " + (", ".join(sorted(sp.sentinels)) or "n/a"),
        privacy_class=sp.privacy_class,
        pct_missing=round(100 * df[c].isna().mean(), 1),
        n_unique=int(s.nunique()),
        observed_min=pd.to_numeric(s, errors="coerce").min() if numeric else "",
        observed_max=pd.to_numeric(s, errors="coerce").max() if numeric else "",
        status=status_of(c),
        historical_issues_fixed="; ".join(f"{k}={fmt_n(v)}" for k, v in fixed.items()),

        note=sp.__dict__.get('note','')
        ))
dd = pd.DataFrame(rows)
dd.to_csv(out("machine", "data_dictionary.csv"), index=False)
pd.DataFrame(vocab).to_csv(out("machine", "controlled_vocabularies.csv"), index=False)

CONV = {
    "missing_values": "Empty cell only. No NA/N/A/'.'/#N/B/-9/999/9999 sentinels.",
    "unknown_policy": ("Unknown-like labels (unk, Unknown, Unspecified) not explicitly defined in the schema are empty." if CFG.unknown_policy == "null"
                       else "Unknown-like labels are unified as the explicit level 'Unknown' in category fields; binary and numeric fields are always empty."),
    "binary_coding": "0 = No, 1 = Yes (clinical flags). Pipeline flags are True/False text until migrated.",
    "years": f"4-digit integers {CFG.year_lo}-{CFG.current_year}; no dates or Excel serials. Smoking start/stop are years.",
    "ages": f"Whole years, 0-{CFG.age_max}.",
    "categories": "One canonical label per concept; trimmed; consistent case; UTF-8 (mojibake repaired).",
    "free_text": "Trimmed only; never merged; treat as potentially identifying.",
    "multi_value": "No delimited multi-value cells in single-value fields (duplicate_on is multi-value by design).",
    "identifiers": "GMID is the row key (unique where present). Other IDs may repeat (same person or sample in several cohorts); see duplicate_group_id / is_representative.",
    "row_quality": "Rows with exclude_column_shift in analysis_flags.csv have unreliable phenotype fields until the source mapping is fixed.",
    "changes": "Edit the rule files in rules/ (field_registry.csv, value_synonyms.csv, "
    "value_synonyms.csv, record_overrides.csv) or hygiene/config.py, regenerate "
    "this file, and bump the version.",
}
# Load optional schema metadata (revision, date, author) if present
metadata_path = Path("rules/schema_metadata.json")
try:
    import json as _json
    with open(metadata_path, "r", encoding="utf-8") as _mf:
        meta = _json.load(_mf)
except Exception:
    meta = {}
# Use a stable version identifier if provided; otherwise fall back to today's date
version_date = meta.get("versionDate", str(date.today()))

json.dump({
    "version": version_date,
    "revision": meta.get("revision"),
    "generatedDate": meta.get("generatedDate", str(date.today())),
    "author": meta.get("author"),
    "conventions": CONV,
    "fields": json.loads(dd.to_json(orient="records"))
},
    open(out("machine", "data_dictionary.json"), "w"), indent=2)
md = [f"# Data Dictionary (v{date.today()})\n", "## Conventions\n", *[f"- **{k}**: {v}" for k, v in CONV.items()],
      "\n## Fields\n",
      md_table(dd[["field", "description", "data_type", "allowed_values_or_range",
                   "privacy_class", "pct_missing", "status", "note"]])]
write_md(out("review", "data_dictionary.md"), highlight_todos("\n".join(md)))
write_manifest("03_build_data_dictionary", __file__, extra=dict(fields=len(dd)))
print("Wrote review/data_dictionary.md, machine/data_dictionary.{csv,json}, "
      "machine/controlled_vocabularies.csv")

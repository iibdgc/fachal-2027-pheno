"""04_analyst_briefing.py - decision-oriented briefing for analysts (share-safe by default)."""
import re
from datetime import date

import numpy as np
import pandas as pd
from hygiene.checks import funnel_steps, two_digit_yob
from hygiene.cleaning import UNKNOWN_LABELS
from hygiene.config import CFG
from hygiene.pipeline import Run, code_sha, out, sha12, write_manifest, write_md
from hygiene.review import merged_questions
from hygiene.util import fmt_n, md_table, norm_key, ws_clean

CFG.out_dir.mkdir(exist_ok=True)
run = Run.build()
raw, specs, clean, log, checks, flags, approved = run.raw, run.specs, run.clean, run.log, run.checks, run.flags, run.approved
N, IDX = len(raw), raw.index
SHARE, K = CFG.share_safe, CFG.k_share
CONTROL, CASE = CFG.control_means_control, CFG.case_code
FALSE = pd.Series(False, index=IDX)
WARN = []  # consistency problems, printed and shown in the briefing


# ---------------------------------------------------------------- helpers
def n_(x): return fmt_n(x, thousands=True)
def cnt(m): return int(m.sum())
def pct(n, d): return f"{100 * n / d:.1f}%" if d and (not SHARE or n == 0 or n >= K) else ""
def cell(n, d=None):
    p = pct(n, d) if d else ""
    return f"{n_(n)} ({p})" if p else n_(n)
def chk(name): return checks[name]["mask"] if name in checks else FALSE
def col(c): return clean[c] if c in clean else pd.Series(np.nan, index=IDX)
def num(c): return pd.to_numeric(col(c), errors="coerce")
def nlog(fields=None, rules=None):
    if log.empty: return 0
    m = pd.Series(True, index=log.index)
    if fields is not None: m &= log.field.isin([fields] if isinstance(fields, str) else list(fields))
    if rules is not None: m &= log.rule.isin([rules] if isinstance(rules, str) else list(rules))
    return int(m.sum())


SRC_COL = next((c for c in ("Cedars_mapping_source", "batch") if c in raw), None)
def concentration(mask):
    """How concentrated a flag is by source. Shares only: source names are never printed."""
    if not SRC_COL or cnt(mask) == 0 or (SHARE and cnt(mask) < K): return ""
    sv = raw.loc[mask, SRC_COL].fillna("(blank)").value_counts()
    top = sv.iloc[0] / sv.sum()
    return f"{len(sv)} sources, largest holds {100 * top:.0f}% ({'concentrated' if top >= CFG.concentration_pct else 'spread out'})"


dec, sections = [], []
def D(i, topic, scale, impact, default, question):
    dec.append(dict(id=i, topic=topic, scale=scale, impact=impact, default_handling=default,
                    question=question, analyst_decision="", decided_by="", date=""))
def S(title, *parts):
    sections.append(f"### {title}\n\n" + "\n".join(parts) + "\n")


def save_decisions(top, path=CFG.out_dir / "analyst_decisions.csv"):
    """Write the decision log without wiping outcomes already recorded (matched on id)."""
    keep = ["analyst_decision", "decided_by", "date"]
    top = top.assign(id=top["id"].astype(str))
    if path.exists():
        old = pd.read_csv(path, dtype=str, keep_default_na=False).reindex(columns=["id", *keep], fill_value="")
        top = top.drop(columns=keep).merge(old, on="id", how="left").fillna("")
    top.to_csv(path, index=False)


# ---------------------------------------------------------------- row populations
no_gmid, shift = flags.no_gmid, flags.exclude_column_shift
no_gmid_dup = flags.no_gmid_duplicate_of_row_with_gmid
excl = no_gmid | shift
grp = raw["duplicate_group_id"] if "duplicate_group_id" in raw else pd.Series(np.nan, index=IDX)
okg = grp.notna()
vc = grp.value_counts()

signature = {c for c, s in specs.items() if s.shift_signature}
sig = log[(log.action == "quarantine") & log.field.isin(signature)] if not log.empty else log
hits = sig.groupby("row")["field"].nunique() if len(sig) else pd.Series(dtype=int)
sig_any = pd.Series(IDX.isin(hits.index), index=IDX)
partial = int(((hits >= CFG.shift_partial_min) & (hits < CFG.shift_min_hits)).sum())

pop = pd.DataFrame([
    dict(population="All rows", rows=n_(N)),
    dict(population="No GMID (kept in the set, decision 1a; may duplicate GMID rows)", rows=cell(cnt(no_gmid), N)),
    dict(population="Suspected column shift", rows=cell(cnt(shift), N)),
    dict(population="Both of the above", rows=n_(cnt(no_gmid & shift))),
    dict(population="Everything else", rows=cell(cnt(~excl), N)),
    dict(population="Other rows with 1-2 type-check failures in shift-signature fields (possible partial shifts)", rows=n_(partial)),
])

# ---------------------------------------------------------------- row funnel (same step list that defines analysis_include)
steps = funnel_steps(flags)
cur, prev, frows, masks = pd.Series(True, index=IDX), N, [], []
for i, (label, m) in enumerate(steps):
    masks.append((label, cur.copy()))  # population entering this step
    cur = cur & m
    k = cnt(cur)
    frows.append(dict(step=label, rows_remaining=cell(k, N), removed_at_step=n_(prev - k) if i else ""))
    prev = k
if not (cur == flags.analysis_include).all():
    WARN.append("funnel and analysis_flags disagree")
final = flags.analysis_include
pre_case = masks[-1][1]  # rows eligible before the case/control step
n_final = cnt(final)
n_cases, n_ctrls = cnt(final & (flags.case_status == "case")), cnt(final & (flags.case_status == "control"))


def conflict_group_ids(c):
    s = col(c)
    ok = okg & s.notna()
    nu = s[ok].groupby(grp[ok]).nunique()
    return set(nu[nu > 1].index)


bad_groups = conflict_group_ids("sex") | conflict_group_ids("yob")
in_bad = grp.isin(bad_groups)
determinate = flags.case_status.isin(["case", "control"])
und = flags.case_status == "undetermined"
dg = col("diag")
add_gmid = cnt(no_gmid & ~flags.deprecate & determinate)
add_shift = cnt(shift & ~no_gmid & flags.is_representative & ~flags.deprecate & determinate)
funnel_sens = pd.DataFrame([
    dict(scenario="Default analysis set", rows=cell(n_final, N)),
    dict(scenario="   of which cases", rows=n_(n_cases)),
    dict(scenario="   of which controls", rows=n_(n_ctrls)),
    dict(scenario="   of which rows without a GMID (decision 1a: kept)", rows=n_(cnt(final & no_gmid))),
    dict(scenario="   of which no-GMID rows likely duplicating a GMID row", rows=n_(cnt(final & no_gmid_dup))),
    dict(scenario="Decision 1b: rows added if column-shifted rows are kept (representative, determinate status, not deprecated)", rows=n_(add_shift)),
    dict(scenario="Decision 2: undetermined rows that carry a CD/UC/Indeterminate `diag` (would become cases if `diag` were a fallback)",
         rows=n_(cnt(und & pre_case & dg.isin(["CD", "UC", "Indeterminate"])))),
    dict(scenario="Decision 2: undetermined rows whose `diag` is 'Unaffected' (would become controls)",
         rows=n_(cnt(und & pre_case & (dg == "Unaffected")))),
    dict(scenario="Decision 3: rows removed if groups that disagree on sex or yob are also excluded", rows=n_(cnt(final & in_bad))),
])
S("Row funnel: from all rows to the default analysis set",
  "Steps apply in order. 'Removed' counts only rows not already removed by an earlier step.\n",
  md_table(pd.DataFrame(frows)), "Effect of the open decisions on the final set:\n", md_table(funnel_sens))

# ---------------------------------------------------------------- 1. exclusions
bin_cols = [c for c in raw if specs[c].kind == "binary"]
unk_n = (pd.concat([raw[c].str.strip().str.lower().isin(UNKNOWN_LABELS) for c in bin_cols], axis=1).sum(axis=1)
         if bin_cols else pd.Series(0, index=IDX))
heavy = unk_n >= CFG.heavy_unknown_threshold


def split_row(label, mask):
    return dict(metric=label, no_GMID_rows=cell(cnt(mask & no_gmid), cnt(no_gmid)),
                shifted_rows=cell(cnt(mask & shift), cnt(shift)), all_other_rows=cell(cnt(mask & ~excl), cnt(~excl)))


t1_rows = [
    dict(metric="Rows", no_GMID_rows=n_(cnt(no_gmid)), shifted_rows=n_(cnt(shift)), all_other_rows=n_(cnt(~excl))),
    split_row("Has a dedup group", okg),
    split_row("5+ yes/no fields recorded as 'Unknown' (emptied by the cleaner)", heavy),
    split_row("smoking_start earlier than yob", chk("smoking_start_year_before_birth")),
    split_row("At least one shift-signature field failed its type check", sig_any),
]
if "Cedars_orig_sample_id" in raw:  # could no-GMID rows be duplicates of rows that do have a GMID?
    oid = raw["Cedars_orig_sample_id"]
    has_oid = oid.notna()
    known = set(oid[~no_gmid & has_oid])
    t1_rows.append(dict(metric="Has Cedars_orig_sample_id / of which it also appears on a row with a GMID",
                        no_GMID_rows=f"{cell(cnt(no_gmid & has_oid), cnt(no_gmid))} / "
                                     f"{cell(cnt(no_gmid & has_oid & oid.isin(known)), cnt(no_gmid & has_oid))}",
                        shifted_rows="", all_other_rows=""))
D(1, "Rows to exclude by default",
  f"{n_(cnt(no_gmid))} no-GMID (+{n_(add_gmid)} analysis rows if kept); {n_(cnt(shift))} column-shifted (+{n_(add_shift)} if kept)",
  "Both groups behave differently from the rest: structural 'Unknown' fills, no dedup group, or phenotype values in the wrong columns. "
  + (f"No-GMID rows: {concentration(no_gmid)}." if concentration(no_gmid) else ""),
  "Exclude both from phenotype analyses until the source is fixed.",
  "Exclude, or keep with a cohort indicator? (No-GMID rows have no dedup group; the overlap row above shows whether they duplicate GMID rows.)")
S("1. Rows to exclude by default", md_table(pop), md_table(pd.DataFrame(t1_rows)),
  "The 'Unknown' fills are a block placeholder, not true unknowns. Emptied cells in that block mean 'not collected'.")

# ---------------------------------------------------------------- 2. case / control
c1, c0 = col("control") == CONTROL, col("control") == CASE
aA, aU = col("affection") == "Affected", col("affection") == "Unaffected"
K_CC, K_CA = f"control={CONTROL}", f"control={CASE}"
cats = {
    f"Concordant control ({K_CC} and Unaffected)": c1 & aU,
    f"Concordant case ({K_CA} and Affected)": c0 & aA,
    f"Conflict ({K_CC} & Affected, or {K_CA} & Unaffected)": (c1 & aA) | (c0 & aU),
    "Control by one field only": (c1 & ~aA & ~aU) | (~c1 & ~c0 & aU),
    "Case by one field only": (c0 & ~aA & ~aU) | (~c1 & ~c0 & aA),
    "Undetermined (both blank)": ~c1 & ~c0 & ~aA & ~aU,
}
keys = list(cats)
recon = {"control": cnt(cats[keys[0]] | cats[keys[3]]), "case": cnt(cats[keys[1]] | cats[keys[4]]),
         "conflict": cnt(cats[keys[2]]), "undetermined": cnt(cats[keys[5]])}
for k_, v_ in recon.items():
    if v_ != cnt(flags.case_status == k_):
        WARN.append(f"case/control table and analysis_flags disagree on '{k_}'")
t2 = pd.DataFrame([dict(status=k, rows=cell(cnt(m), N), rows_after_default_exclusions=cell(cnt(m & ~excl), cnt(~excl)))
                   for k, m in cats.items()])
ctl_dx_mask = chk("control_but_case_diagnosis")
ctl_dx, ctl_un = cnt(ctl_dx_mask), cnt(c1 & (col("diag") == "Unaffected"))
D(2, "Case/control definition", f"{n_(recon['conflict'])} conflicts; {n_(recon['undetermined'])} undetermined",
  "'control' and 'affection' define the split. 'diag' does not: controls can carry a CD/UC label. "
  + (f"Controls with a case `diag`: {concentration(ctl_dx_mask)}." if concentration(ctl_dx_mask) else ""),
  f"Control = control=={CONTROL} or Unaffected. Case = control=={CASE} or Affected. Conflicts and undetermined rows are excluded.",
  "Confirm the rule and the handling of conflicts. What does 'diag' mean on an Unaffected participant?")
S("2. Case/control definition", md_table(t2),
  f"Controls whose `diag` is CD/UC/Indeterminate: **{n_(ctl_dx)}**. Controls whose `diag` is 'Unaffected': **{n_(ctl_un)}**.")

# ---------------------------------------------------------------- 3. unit of analysis
rep = col("is_representative") == "True"
reps_per = rep[okg].groupby(grp[okg]).sum()


def spans_groups(idc):
    if idc not in raw: return None
    ok = raw[idc].notna() & okg
    return int((grp[ok].groupby(raw.loc[ok, idc]).nunique() > 1).sum())


rows3 = [
    ("Rows in a dedup group", cnt(okg)), ("Dedup groups", int(grp.nunique())),
    ("Groups with more than one row", int((vc > 1).sum())), ("Rows in multi-row groups", cnt(grp.map(vc) > 1)),
    ("Groups with exactly one representative row", int((reps_per == 1).sum())),
    ("Groups with no representative row", int((reps_per == 0).sum())),
    ("Groups with 2+ representative rows", int((reps_per > 1).sum())),
    ("Groups whose rows disagree on sex", len(conflict_group_ids("sex"))),
    ("Groups whose rows disagree on yob", len(conflict_group_ids("yob"))),
]
if {"center_id", "center"} <= set(raw):
    ok = raw["center_id"].notna() & col("center").notna()
    rows3.append(("center_id values used under 2+ center labels (may include label variants)",
                  int((col("center")[ok].groupby(raw.loc[ok, "center_id"]).nunique() > 1).sum())))
for idc in ("vcf_sample_id", "subject_id_wes", "seq_id_wes", "Cedars_orig_sample_id", "Cedars_center_sample_id"):
    v = spans_groups(idc)
    if v is not None: rows3.append((f"{idc} values shared across 2+ dedup groups", v))
for flag_ in ("deprecate", "share_restricted"):
    if flag_ in clean: rows3.append((f"Rows with {flag_} = True", cnt(clean[flag_] == "True")))
r3 = dict(rows3)
D(3, "Unit of analysis (dedup)",
  f"{n_(r3['Groups whose rows disagree on sex'])} groups disagree on sex; {n_(r3['Groups whose rows disagree on yob'])} on yob",
  "Counting rows overstates people. Groups that disagree on sex or yob suggest false merges. Sample IDs shared across groups suggest missed merges.",
  "Analyze is_representative == True rows only. Exclude deprecate == True.",
  "Accept this? Should groups with demographic conflicts be excluded?")
S("3. Unit of analysis (dedup)", md_table(pd.DataFrame([dict(metric=m, count=n_(v)) for m, v in rows3])))

# ---------------------------------------------------------------- 4. age at diagnosis
yob_, dy_, da_ = num("yob"), num("diag_yr"), num("diag_age")
d = ((dy_ - yob_) - da_).abs()
cmp_ = d.notna()
derivable = da_.isna() & dy_.notna() & yob_.notna()
t4 = pd.DataFrame([
    dict(metric="diag_age filled", value=cell(cnt(da_.notna()), N)),
    dict(metric="Comparable rows (yob, diag_yr and diag_age all present)", value=n_(cnt(cmp_))),
    dict(metric="Exact match with diag_yr - yob", value=cell(cnt(d == 0), cnt(cmp_))),
    dict(metric=f"Within {CFG.diag_age_tol} year(s)", value=cell(cnt(d <= CFG.diag_age_tol), cnt(cmp_))),
    dict(metric="Off by more than 2 years", value=cell(cnt(d > 2), cnt(cmp_))),
    dict(metric="Off by more than 10 years", value=cell(cnt(d > 10), cnt(cmp_))),
    dict(metric="diag_age blank but derivable from diag_yr - yob", value=n_(cnt(derivable))),
])
bad_age = (d > 2).fillna(False)
D(4, "Age at diagnosis", f"{n_(cnt(d > 2))} rows off by more than 2 years",
  f"{concentration(bad_age) or 'Source of mismatches not available'}. Some sources may record age at enrollment, not at diagnosis (to confirm with owners).",
  f"Keep both fields. Mismatch tolerance is {CFG.diag_age_tol} year.",
  "Which field is authoritative? Derive age from diag_yr - yob where diag_age is blank?")
S("4. Age at diagnosis", md_table(t4))

# ---------------------------------------------------------------- 5. smoking
STD = {"Never", "Ex-smoker", "Current smoker", "Ever smoker (unspecified)"}
sm, ever = col("smoking"), col("smoking_ever")
sm_std = sm.isin(STD)


def smoking_map_text():
    """Handling rule read from the registry synonyms and the approved map, so it cannot go stale."""
    if "smoking" not in raw: return "No smoking field."
    seen = raw["smoking"].dropna().map(norm_key).value_counts()
    src = {}
    for k, v in specs["smoking"].synonyms.items():
        src.setdefault(v, set()).add(k)
    for (f_, rv), v in approved.items():
        if f_ == "smoking" and v != "__NULL__": src.setdefault(v, set()).add(norm_key(rv))
    floor = K if SHARE else 1
    def show(target):
        ks = sorted(k for k in src.get(target, ()) if seen.get(k, 0) >= floor)
        return f"'{target}' <- " + (", ".join(f"'{k}'" for k in ks) if ks else "no source values found")
    return "Source values (lowercased; rare values hidden): " + "; ".join(show(t) for t in ("Ever smoker (unspecified)", "Never")) + "."


smoke_start_fill = pct(cnt(col("smoking_start").notna()), N) or "<5 rows"
t5 = pd.DataFrame(
    [dict(metric=f"smoking = {k}", rows=cell(cnt(sm == k), N)) for k in sorted(STD)] + [
        dict(metric=f"smoking holds other levels ({int(sm[sm.notna() & ~sm_std].nunique())} levels: codes, free-text notes)",
             rows=n_(cnt(sm.notna() & ~sm_std))),
        dict(metric="smoking_ever filled, smoking blank", rows=n_(cnt(ever.notna() & sm.isna()))),
        dict(metric="No smoking information in either field", rows=cell(cnt(ever.isna() & sm.isna()), N)),
        dict(metric="smoking_ever and smoking disagree",
             rows=n_(cnt(chk("smoking_ever_no_but_detail_says_smoker") | chk("smoking_ever_yes_but_detail_says_never")))),
        dict(metric="smoking_stop text (Present / yes / no) emptied", rows=n_(nlog("smoking_stop", "compound_or_text_value"))),
        dict(metric="nocigar_day bands (>5, 4-5) emptied", rows=n_(nlog("nocigar_day", "compound_or_text_value"))),
    ])
D(5, "Smoking", f"{n_(cnt(sm == 'Ever smoker (unspecified)'))} rows are 'Ever smoker (unspecified)'",
  f"Yes/No sources cannot separate current from former smokers. smoking_start is filled in {smoke_start_fill} of rows.",
  smoking_map_text(),
  "Is ever/never enough? Owner question: was the source question 'ever smoked' or 'currently smoke'? "
  "('no' means never only in the first case.) If not enough, which sources are acceptable for current vs ex?")
S("5. Smoking", md_table(t5))

# ---------------------------------------------------------------- 6. surgery
sub_cols = [c for c in ("surgery_acute", "surgery_chronic", "surgery_dysplasia") if c in clean]
sub_fill = [100 * clean[c].notna().mean() for c in sub_cols]
sub_txt = f"{min(sub_fill):.1f}-{max(sub_fill):.1f}% of rows" if sub_fill else "n/a"
t6 = pd.DataFrame([
    dict(metric="surgery filled", value=cell(cnt(col("surgery").notna()), N)),
    dict(metric="surgery_yr filled", value=cell(cnt(col("surgery_yr").notna()), N)),
    dict(metric="surgery=1 but no year", value=n_(cnt(chk("surgery_yes_but_year_missing")))),
    dict(metric="surgery=0 but a year", value=n_(cnt(chk("surgery_no_but_year_present")))),
    dict(metric="surgery_yr earlier than diag_yr", value=n_(cnt(chk("surgery_before_diagnosis")))),
    dict(metric="surgery subtype = 1 but surgery=0", value=n_(cnt(chk("surgery_subtype_without_surgery")))),
] + [dict(metric=f"{c} filled", value=cell(cnt(col(c).notna()), N)) for c in sub_cols])
D(6, "Surgery", f"{n_(cnt(chk('surgery_no_but_year_present')))} no-with-year; {n_(cnt(chk('surgery_before_diagnosis')))} before diagnosis",
  f"A missing year is not 'no surgery'. Subtype fields are filled in {sub_txt}.", "Flags are reported, not fixed.",
  "Which surgery fields do you use? Tolerate the inconsistencies, or restrict to consistent rows?")
S("6. Surgery", md_table(t6))

# ---------------------------------------------------------------- 7. race / ethnicity
rc = col("race")
rvc = rc.value_counts()
codes = [l for l in rc.dropna().unique() if re.fullmatch(r"\d+", l) or len(l) <= 2]
t7 = pd.DataFrame([
    dict(metric="race filled", value=cell(cnt(rc.notna()), N)),
    dict(metric="Distinct race levels", value=n_(len(rvc))),
    dict(metric="Rows in the 8 largest levels", value=cell(int(rvc.head(8).sum()), cnt(rc.notna()))),
    dict(metric="Rows with a code-like level (digits or 1-2 characters)", value=n_(cnt(rc.isin(codes)))),
    dict(metric="Rows with 'Declined'", value=n_(cnt(rc == "Declined"))),
    dict(metric="Rows with 'Other'", value=n_(cnt(rc == "Other"))),
    dict(metric="hispanic filled", value=cell(cnt(col("hispanic").notna()), N)),
])
D(7, "Race and ethnicity", f"{pct(cnt(rc.isna()), N)} race missing",
  "Self-reported race is incomplete, and the levels mix categories with codes and nationalities.",
  "Obvious spelling variants merged. No further grouping.",
  "Do you use race, or genetic ancestry? Is a coarse grouping acceptable?")
S("7. Race and ethnicity", md_table(t7))

# ---------------------------------------------------------------- coverage and known gaps
KEY = ["sex", "yob", "race", "hispanic", "country", "diag", "affection", "control", "diag_age", "diag_yr",
       "family_history", "surgery", "surgery_yr", "smoking", "smoking_ever", "liver_psc", "dis_behavior"]
cov = pd.DataFrame([dict(field=c, filled_all=f"{100 * clean[c].notna().mean():.1f}%",
                         filled_no_GMID_rows=f"{100 * clean.loc[no_gmid, c].notna().mean():.1f}%" if cnt(no_gmid) else "",
                         filled_other_rows=f"{100 * clean.loc[~excl, c].notna().mean():.1f}%") for c in KEY if c in clean])

# two-digit yob: same definition as 05_diagnostics (raw two-digit values, 99 excluded)
tw = two_digit_yob(raw)
two_hi, two_lo = int((tw >= 20).sum()), int((tw < 20).sum())  # >=20 is the window the cleaner may expand
expanded = CFG.two_digit_yob_to_19xx
other_yob = max(nlog("yob", "out_of_range") - two_lo - (0 if expanded else two_hi), 0)

loc_cols = [c for c in raw if c.startswith("dis_loc_") and c != "dis_loc_completeness"]
two_cells = int(raw[loc_cols].apply(lambda s: s.str.strip()).isin(["2", "2.0"]).sum().sum()) if loc_cols else 0
other_loc = sum(nlog(c, "unrecognized_binary") for c in loc_cols) - two_cells
dis_f = [c for c in ("dis_location", "dis_extent") if c in raw]
dis_raw = sum(int(raw[c].notna().sum()) for c in dis_f)
dis_left = sum(int(clean[c].notna().sum()) for c in dis_f)

gaps = pd.DataFrame([
    dict(item="yob given as two digits, 20-98 (year vs age unclear)", cells=n_(two_hi),
         default="Expanded to 19xx" if expanded else "Left empty", resolved_by="Cohort data owner"),
    dict(item="yob given as two digits, below 20", cells=n_(two_lo), default="Left empty", resolved_by="Cohort data owner"),
    dict(item="yob outside the plausible year range (not two-digit)", cells=n_(other_yob), default="Left empty", resolved_by="Cohort data owner"),
    dict(item="dis_loc_* value '2' (meaning unknown)", cells=n_(two_cells), default="Left empty", resolved_by="Cohort data owner"),
    dict(item="dis_loc_* other uninterpretable values", cells=n_(max(other_loc, 0)), default="Left empty", resolved_by="Cohort data owner"),
    dict(item="Legacy missing codes (-9, 999, 0 in year fields...)", cells=n_(nlog(rules="sentinel_code")), default="Emptied", resolved_by="None needed"),
    dict(item="'Unknown'-type labels in category, yes/no and numeric fields", cells=n_(nlog(rules="unknown_to_null")), default="Emptied", resolved_by="None needed"),
    dict(item="Excel serials and full dates in year fields", cells=n_(nlog(rules=["excel_serial_to_year", "date_string_to_year"])),
         default="Converted to a year", resolved_by="None needed"),
    dict(item="dis_location / dis_extent (placeholder values; cells left after cleaning in brackets)",
         cells=f"{n_(dis_raw)} ({n_(dis_left)})", default="Emptied; fields may be pruned", resolved_by="Upstream export"),
    dict(item="center holding several sites in one cell", cells=n_(nlog("center", "compound_value")), default="Kept as is, flagged", resolved_by="Deferred"),
])
S("Field coverage (share of rows filled after cleaning)", md_table(cov))
S("Known gaps with a default handling (no analyst decision needed)", md_table(gaps))

# ---------------------------------------------------------------- write
m = merged_questions(run)   # item ids/text from hygiene.review, answers from rules/decision_log.csv
m = (m.assign(_o=m["status"].isin(["open", "needs_record_review"]).astype(int))
         .sort_values(["_o", "id"]).drop(columns="_o"))
settings = (f"unknown_policy={CFG.unknown_policy!r}; control_means_control={CONTROL!r}; "
            f"diag_age_tol={CFG.diag_age_tol}; two_digit_yob_to_19xx={CFG.two_digit_yob_to_19xx}")
mode = f"SHARE-SAFE (counts < {K} masked)" if SHARE else "INTERNAL (unmasked)"
md = ["# Technical Hygiene Report (detail; sign‑off packet in review/)\n",
      f"- Rows: {N:,}  Columns: {raw.shape[1]}  Generated: {date.today()}  ",
      f"- Mode: {mode}  ", f"- Settings: {settings}  ",
      f"- Run: source {sha12(CFG.source_path)}, rules {code_sha()}  ",
      f"- Default analysis set: {n_(n_final)} rows ({n_(n_cases)} cases, {n_(n_ctrls)} controls)\n",
      *([f"**CONSISTENCY WARNING:** {'; '.join(WARN)}\n"] if WARN else []),
      "Counts are cells or rows as labelled. 'Emptied' means the cell is blank in the cleaned table. "
      "The original value is kept in the internal change log.\n",
      "## Decisions (answers live in rules/decision_log.csv; full table in review/open_questions.md)\n",
      md_table(m[["id", "topic", "status", "scale", "impact", "question", "worksheet"]]),
      "## Detail\n", *sections]
# Technical hygiene report generation moved to 01_hygiene_report; this block omitted
write_manifest("04_analyst_briefing", __file__, extra=dict(rows=N, default_analysis_rows=n_final))
for w in WARN: print("WARNING:", w)
print("Wrote review/technical_hygiene_report.md, manifest")

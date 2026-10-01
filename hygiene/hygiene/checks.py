"""Cross-field checks and the single definition of the default analysis set."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .cleaning import NEVER_KEYS
from .config import CFG
from .util import norm_key, ws_clean

SIGNATURE_NOTE = "shift signature = registry rows flagged shift_signature"


def is_never_smoker(v) -> bool:
    return isinstance(v, str) and norm_key(v) in NEVER_KEYS


def two_digit_yob(raw: pd.DataFrame) -> pd.Series:
    """Raw two-digit yob values (99 excluded: it is a missing code). One definition for 04 and 05."""
    if "yob" not in raw:
        return pd.Series(dtype=int)
    y = raw["yob"].dropna().map(ws_clean)
    y = y[y.str.fullmatch(r"\d{2}(\.0+)?")]
    n = y.astype(float).astype(int)
    return n[n != 99]


def cross_field_checks(clean: pd.DataFrame, log: pd.DataFrame | None, specs: dict) -> dict:
    """Pass the cleaning log to enable suspected_column_shift. Other checks skip rows flagged as shifted."""
    n = lambda c: pd.to_numeric(clean[c], errors="coerce") if c in clean else None
    yob, dy, da, sy, ry = n("yob"), n("diag_yr"), n("diag_age"), n("surgery_yr"), n("review_yr")
    ss, se, cig = n("smoking_start"), n("smoking_stop"), n("nocigar_day")
    checks = {}
    CTL, CASE = CFG.control_means_control, CFG.case_code

    def add(name, sev, desc, mask):
        if mask is not None:
            checks[name] = dict(severity=sev, description=desc, mask=mask.fillna(False).astype(bool))

    shift = None
    if log is not None and len(log):
        signature = {c for c, s in specs.items() if s.shift_signature}
        q = log[(log["action"] == "quarantine") & log["field"].isin(signature)]
        hits = q.groupby("row")["field"].nunique()
        shift = pd.Series(False, index=clean.index)
        shift.loc[hits[hits >= CFG.shift_min_hits].index] = True
        add("suspected_column_shift", "high",
            f">= {CFG.shift_min_hits} of the signature fields quarantined in one row (source columns likely shifted)", shift)
    if yob is not None and dy is not None and da is not None:
        add("diag_age_inconsistent_with_yob_and_diag_yr", "high",
            f"|(diag_yr - yob) - diag_age| > {CFG.diag_age_tol}", ((dy - yob) - da).abs() > CFG.diag_age_tol)
    if yob is not None and dy is not None:
        add("diag_before_birth", "high", "diag_yr < yob", dy < yob)
    if dy is not None and sy is not None:
        add("surgery_before_diagnosis", "medium", "surgery_yr < diag_yr", sy < dy)
    if dy is not None and ry is not None:
        add("diagnosis_after_review", "medium", "diag_yr > review_yr", dy > ry)
    if ss is not None and se is not None:
        add("smoking_stop_before_start", "medium", "smoking_stop < smoking_start", se < ss)
    if yob is not None and ss is not None:
        add("smoking_start_year_before_birth", "high", "smoking_start < yob", ss < yob)
    if "surgery" in clean and "surgery_yr" in clean:
        add("surgery_no_but_year_present", "medium", "surgery == 0 but surgery_yr filled",
            (clean["surgery"] == "0") & clean["surgery_yr"].notna())
        add("surgery_yes_but_year_missing", "low", "surgery == 1 but surgery_yr blank",
            (clean["surgery"] == "1") & clean["surgery_yr"].isna())
        add("surgery_blank_but_year_present", "low", "surgery blank but surgery_yr filled",
            clean["surgery"].isna() & clean["surgery_yr"].notna())
    if "surgery" in clean:
        sub = [c for c in ("surgery_acute", "surgery_chronic", "surgery_dysplasia") if c in clean]
        if sub:
            add("surgery_subtype_without_surgery", "medium", "a surgery_* subtype is 1 but surgery == 0",
                (clean["surgery"] == "0") & (clean[sub] == "1").any(axis=1))
    if "smoking_ever" in clean and "smoking" in clean:
        nd = clean["smoking"].map(is_never_smoker)
        add("smoking_ever_no_but_detail_says_smoker", "high", "smoking_ever == 0 but smoking detail is not 'never'",
            (clean["smoking_ever"] == "0") & clean["smoking"].notna() & ~nd)
        add("smoking_ever_yes_but_detail_says_never", "high", "smoking_ever == 1 but smoking detail is 'never'",
            (clean["smoking_ever"] == "1") & nd)
        if cig is not None:
            add("cigarettes_but_never_smoker", "medium", "nocigar_day > 0 but smoking_ever == 0",
                (cig > 0) & (clean["smoking_ever"] == "0"))
    if "control" in clean:
        is_ctl = clean["control"] == CTL
        if "diag" in clean:
            add("control_but_case_diagnosis", "high", f"control == {CTL} but diag is CD/UC/Indeterminate",
                is_ctl & clean["diag"].isin(["CD", "UC", "Indeterminate"]))
        if "affection" in clean:
            add("control_but_affected", "high", f"control == {CTL} but affection == Affected",
                is_ctl & (clean["affection"] == "Affected"))
    if "diag" in clean and "affection" in clean:
        add("diag_unaffected_but_affected", "medium", "diag == Unaffected but affection == Affected",
            (clean["diag"] == "Unaffected") & (clean["affection"] == "Affected"))
    if shift is not None:
        for k, c in checks.items():
            if k != "suspected_column_shift":
                c["mask"] = c["mask"] & ~shift
    return checks


def funnel_steps(f: pd.DataFrame) -> list:
    """Ordered inclusion steps. analysis_include is their AND, and 04's funnel is built from the same list."""
    steps = [("All rows", pd.Series(True, index=f.index))]
    if CFG.exclude_no_gmid:
        steps.append(("Has a GMID", ~f.no_gmid))
    reps = f.is_representative
    if not CFG.exclude_no_gmid:  # decision 1a: rows that never entered the dedup pipeline are exempt
        reps = reps | f.no_gmid
    steps += [
        ("Not a suspected column shift", ~f.exclude_column_shift),
        ("Dedup representative row" + (" (no-GMID rows exempt)" if not CFG.exclude_no_gmid else ""),
         reps),
        ("Not deprecated", ~f.deprecate),
        ("Determinate case/control status (not conflict or undetermined)",
         f.case_status.isin(["case", "control"])),
    ]
    return steps


def analysis_flags(raw: pd.DataFrame, clean: pd.DataFrame, checks: dict) -> pd.DataFrame:
    idx = raw.index
    col = lambda c: clean[c] if c in clean else pd.Series(np.nan, index=idx, dtype=object)
    f = pd.DataFrame(index=idx)
    f["no_gmid"] = (raw["GMID"].isna() if "GMID" in raw
                    else pd.Series(False, index=idx)).astype(bool)
    f["exclude_column_shift"] = (checks["suspected_column_shift"]["mask"] if
                                 "suspected_column_shift" in checks
                                 else pd.Series(False, index=idx)).astype(bool)
    ctl = (col("control") == CFG.control_means_control) | (col("affection") == "Unaffected")
    case = (col("control") == CFG.case_code) | (col("affection") == "Affected")
    f["case_status"] = np.select([ctl & ~case, case & ~ctl, ctl & case],
                                 ["control", "case", "conflict"], "undetermined")
    f["is_representative"] = col("is_representative") == "True"
    f["deprecate"] = col("deprecate") == "True"
    # decision 1a companion: no-GMID rows whose orig sample id also appears on a GMID row
    if "GMID" in raw and "Cedars_orig_sample_id" in raw:
        known = set(raw.loc[raw["GMID"].notna(), "Cedars_orig_sample_id"].dropna())
        f["no_gmid_duplicate_of_row_with_gmid"] = (
            f.no_gmid & raw["Cedars_orig_sample_id"].fillna("").isin(known))
    else:
        f["no_gmid_duplicate_of_row_with_gmid"] = pd.Series(False, index=idx)
    inc = pd.Series(True, index=idx)
    for _, m in funnel_steps(f):
        inc &= m
    f["analysis_include"] = inc
    return f

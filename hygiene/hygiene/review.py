"""Review packet: rulebook, what-changed, open items, worksheets, browsable records."""

from __future__ import annotations

import html
import re
from datetime import date

import numpy as np
import pandas as pd

from .checks import two_digit_yob
from .cleaning import GLOBAL_PLACEHOLDERS, UNKNOWN_LABELS
from .config import CFG
from .pipeline import code_sha, sha12
from .util import fmt_n, highlight_todos, md_table

KIND_PLAIN = {
    "identifier": "identifier",
    "group_key": "label (grouping)",
    "category": "category (label)",
    "binary": "yes/no (0/1)",
    "bool_text": "True/False flag",
    "pipeline_text": "pipeline output",
    "year": "year (YYYY)",
    "age": "age (years)",
    "count": "count",
    "free_text": "free text",
    "derived": "derived upstream (goes stale after cleaning)",
}
FLAG_PLAIN = {
    "deferred": "deferred: cleaned but set aside from review",
    "hide_values": "values never listed in shareable files",
    "reject_year": "a calendar year here is an error",
    "shift_signature": "counts toward column-shift detection",
}
REVIEW_COLS = ["reviewer_decision", "reviewer", "date", "notes"]

RULE_OUTCOME = {
    "whitespace_trim": "tidied",
    "float_formatted_int": "tidied",
    "rounded_non_integer": "tidied",
    "text_to_zero": "tidied",
    "excel_serial_to_year": "converted",
    "date_string_to_year": "converted",
    "two_digit_year_expanded": "converted",
    "variant_merge": "merged",
    "approved_map": "merged",
    "record_override": "record correction",
    "unknown_to_null": "emptied (unknown label)",
    "blank_to_null": "emptied (blank)",
    "null_token": "emptied (null token)",
    "sentinel_code": "emptied (missing code)",
    "placeholder_value": "emptied (placeholder text)",
    "approved_null": "emptied (approved map)",
    "compound_value": "kept, flagged (multi-value)",
    "compound_or_text_value": "removed (uninterpretable text)",
    "year_in_non_year_field": "removed (uninterpretable)",
    "excel_serial_in_nonyear_field": "removed (uninterpretable)",
    "date_string_in_non_date_field": "removed (uninterpretable)",
    "out_of_range": "removed (out of range)",
    "non_integer_value": "removed (uninterpretable)",
    "unrecognized_binary": "removed (uninterpretable)",
    "year_in_category_field": "removed (uninterpretable)",
}


def record_ids(raw: pd.DataFrame) -> pd.Series:
    if "GMID" in raw:
        g = raw["GMID"].astype("object")
        return g.where(g.notna(), "line" + (raw.index + 2).astype(str))
    return "line" + (raw.index + 2).astype(str)


def decision_log_df() -> pd.DataFrame:
    p = CFG.decision_log_path
    if not p.exists():
        return pd.DataFrame(
            columns=["id", "topic", "status", "decision", "decided_by", "date", "notes"]
        )
    d = pd.read_csv(p, dtype=str, keep_default_na=False)
    for c in d.columns:
        d[c] = d[c].astype(str).str.strip()
    return d.set_index("id") if "id" in d.columns else d


# ---------------------------------------------------------------- open items
def open_items(run) -> pd.DataFrame:
    raw, clean, log, checks, flags = run.raw, run.clean, run.log, run.checks, run.flags
    items = []

    def add(i, topic, scale, impact, default_, question, worksheet=""):
        items.append(
            dict(
                id=i,
                topic=topic,
                scale=scale,
                impact=impact,
                default_handling=default_,
                question=question,
                worksheet=worksheet,
            )
        )

    def num(c):
        return pd.to_numeric(clean[c], errors="coerce") if c in clean else None

    def conf_groups(c):
        if c not in clean or "duplicate_group_id" not in raw:
            return 0
        g = raw["duplicate_group_id"]
        s = clean[c]  # was raw[c]  -> use cleaned, matches worksheet + briefing
        ok = g.notna() & s.notna()
        if not ok.any():
            return 0
        nu = s[ok].groupby(g[ok]).nunique()
        return int((nu > 1).sum())

    shift_n = (
        int(checks["suspected_column_shift"]["mask"].sum())
        if "suspected_column_shift" in checks
        else 0
    )
    cs = flags.case_status.value_counts().to_dict()

    add(
        "1b",
        "Rows with suspected column shifts",
        f"{fmt_n(shift_n)} rows flagged (3+ fields landed in the wrong columns)",
        "Values in these rows are in the wrong columns; the cleaner cannot repair them, "
        "and they are excluded from the analysis set",
        "Excluded until the source export is fixed",
        "Confirm exclusion, or schedule a source fix first",
        "column_shift",
    )
    add(
        "2",
        "Case vs control definition",
        f"{fmt_n(cs.get('conflict', 0))} rows where the two fields disagree; "
        f"{fmt_n(cs.get('undetermined', 0))} rows where both are blank",
        "control field and Affection status define the split; conflicts and undetermined rows are excluded",
        "control = control==1 or Affection=Unaffected; case = control==0 or Affection=Affected; "
        "exclude conflicts and undetermined",
        "Confirm the definition. What does 'diag' mean for a participant recorded as Unaffected?",
        "case_control",
    )
    sex_c, yob_c = conf_groups("sex"), conf_groups("yob")
    add(
        "3",
        "Unit of analysis (dedup)",
        f"{fmt_n(sex_c)} dedup groups whose rows disagree on sex; {fmt_n(yob_c)} disagree on year of birth",
        "A group that disagrees on sex/year of birth suggests a bad merge; the same sample ID in two "
        "groups suggests a missed merge",
        "Analyze is_representative = True rows only; exclude deprecate = True",
        "Accept this unit of analysis? Exclude groups with demographic conflicts?",
        "dedup",
    )

    dy, yobv, dav = num("diag_yr"), num("yob"), num("diag_age")
    n_bad = 0
    if dy is not None and yobv is not None and dav is not None:
        n_bad = int((((dy - yobv) - dav).abs() > 2).fillna(False).sum())
    add(
        "4",
        "Age at diagnosis",
        f"{fmt_n(n_bad)} rows where age at diagnosis disagrees with "
        "year of diagnosis minus year of birth by more than 2 years",
        "The fields may record different things (age at enrollment vs age at diagnosis)",
        f"Keep both fields; QC flags >{CFG.diag_age_tol} yr (diagnostics), this sheet lists the clear >2-yr outliers",
        "Which field is authoritative? Derive age from years where it is blank?",
        "diag_age",
    )

    n_everu = (
        int((clean["smoking"] == "Ever smoker (unspecified)").sum())
        if "smoking" in clean
        else 0
    )
    add(
        "5",
        "Smoking status granularity",
        f"{fmt_n(n_everu)} rows are 'Ever smoker (unspecified)'",
        "Sources that recorded yes/no cannot separate current from former smokers",
        "Keep ever/never as-is; no reclassification",
        "Is ever/never sufficient? Which sources are acceptable for current vs former?",
        "smoking",
    )

    _surg = [
        k
        for k in (
            "surgery_yes_but_year_missing",
            "surgery_no_but_year_present",
            "surgery_before_diagnosis",
            "surgery_subtype_without_surgery",
        )
        if k in checks
    ]
    s_chk = sum(int(checks[k]["mask"].sum()) for k in _surg)
    surgery_ws_rows = (
        int(pd.concat([checks[k]["mask"] for k in _surg], axis=1).any(axis=1).sum())
        if _surg
        else 0
    )
    add(
        "6",
        "Surgery fields",
        f"{fmt_n(s_chk)} check-hits across inconsistent surgery entries "
        "(surgery flag without year, year without surgery, year before diagnosis, subtype without surgery); "
        f"{fmt_n(surgery_ws_rows)} unique rows - see worksheet",
        "Surgery flag, year and subtypes disagree in these rows; downstream surgery analyses would mis-score them",
        "Flagged, not fixed - the raw fields are kept; the conflicting rows are in the worksheet for review",
        "Which field is authoritative - flag, year or subtype? Correct the year, or leave conflicts to clinical review?",
        "surgery",
    )

    if "race" in clean:
        rc = clean["race"].dropna().astype(str)
        n_code = int(
            rc.map(lambda v: bool(re.fullmatch(r"\d+", v)) or len(v) <= 2).sum()
        )
        n_miss = int(clean["race"].isna().sum())
    else:
        n_code = n_miss = 0
    add(
        "7",
        "Race and ethnicity",
        f"{fmt_n(n_miss)} rows without race; {fmt_n(n_code)} rows with "
        "a code-like level",
        "Self-reported race is incomplete; levels mix categories, codes and nationalities",
        "Obvious spelling variants merged; no further grouping",
        "Use self-reported race or genetic ancestry? Is a coarse grouping acceptable?",
        "race",
    )

    unc = [c for c, s in run.specs.items() if not s.classified and not s.deferred]
    if unc:
        add(
            "A1",
            "Fields missing from the registry (auto-typed)",
            f"{len(unc)} fields: " + ", ".join(f"`{c}`" for c in unc),
            "Typed automatically from observed values; may be wrong",
            "Treated as category (few levels) or free text",
            "Add each field to rules/field_registry.csv with its type and a description",
        )
    if run.absent:
        add(
            "A2",
            "Registry rows that match no column",
            ", ".join(f"`{c}`" for c in run.absent),
            "The source no longer contains these fields",
            "Listed in the hygiene report",
            "Remove or rename the registry rows",
        )
    empty_after = [
        c
        for c in raw.columns
        if raw[c].notna().any() and clean[c].isna().all() and not run.specs[c].deferred
    ]
    if empty_after:
        add(
            "A3",
            "Fields 100% empty after cleaning",
            ", ".join(f"`{c}`" for c in empty_after),
            "Had values in the source; nothing survived cleaning",
            "Empty",
            "Fix the upstream export or drop the fields",
        )
    if (
        len(log)
        and log.rule.isin(
            ["compound_value", "placeholder_value", "year_in_category_field"]
        ).any()
    ):
        n_comp = int((log.rule == "compound_value").sum())
        n_plc = int((log.rule == "placeholder_value").sum())
        n_yrc = int((log.rule == "year_in_category_field").sum())
        flds = (
            log[
                log.rule.isin(
                    ["compound_value", "placeholder_value", "year_in_category_field"]
                )
            ]
            .field.unique()
            .tolist()
        )
        add(
            "A4",
            "Cells the cleaner did not want to change",
            f"{fmt_n(n_comp)} multi-value cells; {fmt_n(n_plc)} placeholder cells; "
            f"{fmt_n(n_yrc)} years/notes in category fields - in: "
            + ", ".join(f"`{f}`" for f in flds),
            "Several values in one cell, placeholder text from an export bug, or a free-text note "
            "where a label is expected",
            "Multi-value kept and flagged; placeholders and years/notes emptied",
            "Split multi-value fields, choose a primary, or fix the upstream export",
            "value_issues",
        )
    sm_chk = sum(
        int(checks[k]["mask"].sum())
        for k in (
            "smoking_ever_no_but_detail_says_smoker",
            "smoking_ever_yes_but_detail_says_never",
            "cigarettes_but_never_smoker",
        )
        if k in checks
    )
    if sm_chk:
        add(
            "A5",
            "Smoking fields that disagree with each other",
            f"{fmt_n(sm_chk)} rows where smoking_ever contradicts smoking detail or cigarettes/day",
            "The two smoking fields do not agree",
            "Flagged, not fixed",
            "Confirm which field is authoritative per source",
            "smoking",
        )
    tw = two_digit_yob(clean)
    if len(tw):
        two = tw[tw >= 20]
        # Only flag if two‑digit YOB handling is not set to auto‑expand.
        default_handling = "Left empty" if not CFG.two_digit_yob_to_19xx else "Expanded to 19xx"
        # Suppress open‑item when auto‑expansion is enabled because the raw values are corrected.
        if not CFG.two_digit_yob_to_19xx:
            add(
                "A6",
                "Two-digit years of birth",
                f"{fmt_n(len(tw))} values ({fmt_n(len(two))} in 20-98)",
                "Unclear whether the value is a year (19xx) or an age",
                default_handling,
                "Year or age? Confirm with the cohort owner (evidence: 05_diagnostics, section 3)",
            )
    add(
        "A7",
        "Value synonym review",
        f"{fmt_n(len(run.approved))} synonym mappings in effect; suggestions in "
        "review/value_map_suggestions.csv",
        "Every approved row is a permanent label change",
        "Applied on every run",
        "Clinical sign-off of rules/value_synonyms.csv per field before release",
    )
    derived = sorted(
        c for c, s in run.specs.items() if s.kind == "derived" and not s.deferred
    )
    if derived:
        add(
            "A8",
            "Derived fields that go stale",
            ", ".join(f"`{c}`" for c in derived),
            "Computed upstream from the raw data; not updated after cleaning",
            "Left as-is",
            "Recompute upstream, drop them, or mark them deferred",
        )
    add(
        "A9",
        "'Unknown' policy",
        f"unknown_policy = '{CFG.unknown_policy}': unknown-like labels are "
        + (
            "emptied"
            if CFG.unknown_policy == "null"
            else "kept as the explicit level 'Unknown'"
        ),
        "Applies to every unknown-like label in the table",
        "As set in hygiene/config.py",
        "Confirm the treatment of unknown-like labels",
    )
    return pd.DataFrame(items)


def merged_questions(run) -> pd.DataFrame:
    items = open_items(run)
    d = decision_log_df().reset_index()
    if "topic" in d.columns:
        d = d.drop(columns=["topic"])  # the item's topic is authoritative
    merged = items.merge(d, on="id", how="left")
    for c in ["status", "decision", "decided_by", "date", "notes"]:
        if c not in merged.columns:
            merged[c] = ""
        merged[c] = merged[c].fillna("").astype(str).str.strip()
    merged["status"] = merged["status"].replace("", "open")
    return merged


def open_questions_md(run) -> str:
    m = merged_questions(run)
    n_open = int(m.status.isin(["open", "needs_record_review"]).sum())
    return "\n".join(
        [
            "# Open decisions and questions",
            "",
            f"- {len(m)} items; {n_open} still open. Answer in `rules/decision_log.csv`; this file "
            "is regenerated on every run and keeps recorded answers.  ",
            "- Items with a worksheet mean the question is settled by looking at records "
            "(sheets in `review/review_worksheets/`).  ",
            "- Counts are masked as `<5` in share-safe mode.",
            "",
            md_table(
                m[
                    [
                        "id",
                        "topic",
                        "status",
                        "scale",
                        "default_handling",
                        "question",
                        "worksheet",
                        "decision",
                        "decided_by",
                        "date",
                    ]
                ]
            ),
        ]
    )


# ------------------------------------------------------ rulebook
OUTCOME_ORDER = [
    "tidied",
    "converted",
    "merged",
    "emptied (unknown label)",
    "emptied (blank)",
    "emptied (null token)",
    "emptied (missing code)",
    "emptied (placeholder text)",
    "emptied (approved map)",
    "removed (uninterpretable text)",
    "removed (uninterpretable)",
    "removed (out of range)",
    "kept, flagged (multi-value)",
    "record correction",
    "review",
]


def _hidden(sp) -> bool:
    return bool(CFG.share_safe and sp.hide_values)


def rulebook_md(run) -> str:
    """Generate the Rulebook markdown.

    This version lists:
    * every global setting from `hygiene/config.py`
    * magic‑number thresholds (rules/magic_number_thresholds.csv)
    * manual overrides (rules/record_overrides.csv)
    * a consolidated table of field‑specific policies (including the new `drop_column` flag)
    * a note about value‑synonym mapping
    * built‑in defaults (hard‑coded sentinel sets, numeric bounds, etc.)
    """
    specs, approved = run.specs, run.approved
    L = [
        "# Rulebook — what rules are in effect",
        "",
        f"Generated {date.today()} from `rules/` (rules hash `{code_sha()}`). "
        "Every line on this page is a human decision recorded in the rule files; "
        "the pipeline only applies what is written here.",
        "",
        "## Global policies (from `hygiene/config.py` and `rules/magic_number_thresholds.csv`)",
        "",
        f"- Unknown-like labels (Unknown, Unspecified, unk...): "
        + (
            "emptied, treated as missing"
            if CFG.unknown_policy == "null"
            else "kept as the explicit level 'Unknown'"
        )
        + ".",
        f"- Case/control: `control = {CFG.control_means_control}` is control, "
        f"`control = {CFG.case_code}` is case; `affection` (Affected/Unaffected) is used alongside. "
        "Conflicts and blanks are excluded from analyses.",
        f"- Age at diagnosis: `diag_age` and years are both kept; mismatches over "
        f"{CFG.diag_age_tol} year(s) are flagged, never corrected.",
        f"- Two-digit years of birth (20–98): "
        + (
            "expanded to 19xx"
            if CFG.two_digit_yob_to_19xx
            else "left empty (unclear whether year or age — decision A6)"
        )
        + ".",
        f"- Column shift: {CFG.shift_min_hits}+ type failures in shift-signature fields in one row "
        "moves that row out of the analysis set.",
        f"- Rows without a GMID: "
        + (
            "excluded"
            if CFG.exclude_no_gmid
            else "kept in the analysis set (decision 1a, 2026-10-01)"
        )
        + ".",
        f"- Sharing mode: "
        + (
            f"counts below {CFG.k_share} masked as '<5'; no names, IDs or values of hidden fields are shown"
            if CFG.share_safe
            else "OFF — internal mode, nothing masked"
        ),
        "",
        "## Built‑in defaults (hard‑coded in the code)",
        "",
        "- Default sentinels (applied to all fields unless overridden): `-9, 99, 999, 9999, NA, N/A, na, unk, Unknown, ., un`.",
        "- Kind‑specific sentinel sets (see `hygiene/registry.py`): e.g., `binary` adds `9, un, refused, refused or unknown, declined, not specified`.",
        f"- Numeric bounds for `age` and `count` are taken from the `CFG` defaults (`age_max = {CFG.age_max}`, `count_max = {CFG.count_max}`) via `KIND_BOUNDS` in `registry.py`.",
        "- Column‑shift detection uses a hard‑coded note in `hygiene/checks.py` and the threshold `CFG.shift_min_hits` (already listed under global policies).",
        "",
        "## Fields",
        "",
    ]
    for c, sp in specs.items():
        notes = [
            n
            for n, on in (
                ("deferred (set aside from review)", sp.deferred),
                ("values hidden in shareable files", _hidden(sp)),
                ("a calendar year in this field is an error", sp.reject_year),
                ("counts toward column-shift detection", sp.shift_signature),
            )
            if on
        ]
        syn = sp.synonyms or {}
        apr = {rv: v for (f_, rv), v in approved.items() if f_ == c and v != "__NULL__"}
        apr_null = sorted(
            rv for (f_, rv), v in approved.items() if f_ == c and v == "__NULL__"
        )
        L += [
            f"### `{c}` — {KIND_PLAIN.get(sp.kind, sp.kind)}",
            "",
            f"Description: {sp.description or '**no description — needs clinical confirmation**'}",

        ]
        if notes:
            L.append("Notes: " + "; ".join(notes))
        if sp.sentinels:
            L.append(
                f"Missing = empty cell only. These legacy codes are emptied: {', '.join(sorted(sp.sentinels))}"
            )
        if syn:
            L.append(
                "Merges: "
                + (
                    f"{len(syn)} source variants unified (values hidden in shareable files)."
                )
                if _hidden(sp)
                else "; ".join(f"'{k}' to '{v}'" for k, v in sorted(syn.items()))
            )
        if apr or apr_null:
            if _hidden(sp):
                L.append(
                    f"Approved changes: {len(apr)} label change(s), {len(apr_null)} confirm-empty mapping(s) "
                    "(values hidden in shareable files; see `rules/value_synonyms.csv`)"
                )
            else:
                txt = "; ".join(f"'{rv}' to '{v}'" for rv, v in sorted(apr.items()))
                if apr_null:
                    txt += "; confirmed empty: " + ", ".join(repr(x) for x in apr_null)
                L.append("Approved changes: " + (txt or ""))
        L.append("")
    return highlight_todos("\n".join(L))


# ---------------------------------------------------------------------
# New comprehensive Rulebook implementation (overrides previous one)
# ---------------------------------------------------------------------


def _rulebook_md_full(run) -> str:
    """Generate an exhaustive Rulebook markdown.

    This version lists:
    * every global setting from `hygiene/config.py`
    * magic‑number thresholds (rules/magic_number_thresholds.csv)
    * manual overrides (rules/record_overrides.csv)
    * a consolidated table of field‑specific policies (including the new `drop_column` flag)
    * a note about value‑synonym mapping
    * built‑in defaults (hard‑coded sentinel sets, numeric bounds, etc.)
    """
    specs, approved = run.specs, run.approved
    from dataclasses import asdict

    # 1️⃣ Global settings (alphabetical)
    cfg_dict = asdict(CFG)
    desc_map = {
        "source_path": "Input table path (relative to repo root).",
        "out_dir": "Output directory for all pipeline artefacts.",
        "registry_path": "Path to field_registry.csv.",
        "synonyms_path": "Path to value_synonyms.csv.",
        "decision_log_path": "Path to decision_log.csv.",
        "overrides_path": "Path to record_overrides.csv.",
        "share_safe": "When True, masks low counts and hides IDs.",
        "k_share": "Threshold below which counts are masked as <5.",
        "max_vocab_levels": "Maximum number of categorical levels shown before truncating in the data dictionary.",
        "heavy_unknown_threshold": "Number of unknown‑like binary fields that flags a row as 'heavy unknown'.",
        "two_digit_yob_min": "Lower bound for treating two‑digit year of birth as 19xx window.",
        "issue_group_min": "Minimum number of rows for an issue group to be reported in diagnostics.",
        "suspect_quarantine_min": "Rows with >= this many quarantined fields are flagged as suspect shifted rows.",
        "fill_rate_diff_pct": "Percent‑difference threshold for reporting fill‑rate differences.",
        "concentration_pct": "Top‑source concentration proportion for 'concentrated' vs 'spread out' description.",
        "shift_partial_min": "Lower bound for partial shift detection.",
        "two_digit_yob_expand_confidence": "Confidence required to auto‑expand two‑digit YOB.",
        "current_year": "Current year (derived from system date).",
        "year_lo": "Earliest plausible year.",
        "age_max": "Maximum plausible age.",
        "count_max": "Maximum plausible count.",
        "serial_lo": "Lower bound for Excel serial dates.",
        "serial_hi": "Upper bound for Excel serial dates.",
        "unknown_policy": "How unknown‑like labels are handled.",
        "two_digit_yob_to_19xx": "Whether two‑digit YOB are auto‑expanded to 19xx.",
        "diag_age_tol": "Slack (years) for diag_age vs diag_yr‑yob comparison.",
        "control_means_control": "Value that indicates a control participant.",
        "shift_min_hits": "Number of shift‑signature fields quarantined before marking a row as suspected shift.",
        "exclude_no_gmid": "Whether rows without a GMID are excluded from the analysis set.",
    }
    L = [
        "# Rulebook — what rules are in effect",
        "",
        f"Generated {date.today()} from `rules/` (rules hash `{code_sha()}`). "
        "Every line on this page is a human decision recorded in the rule files; "
        "the pipeline only applies what is written here.",
        "",
        "## Global policies (from `hygiene/config.py` and `rules/magic_number_thresholds.csv`)",
        "",
    ]
    # Separate file‑path settings into their own subsection
    file_path_keys = {
        "source_path",
        "out_dir",
        "registry_path",
        "synonyms_path",
        "decision_log_path",
        "overrides_path",
    }
    # File paths subsection
    L.append("### File paths")
    L.append("")
    for key in sorted(cfg_dict.keys()):
        if key not in file_path_keys:
            continue
        val = cfg_dict[key]
        if hasattr(val, "as_posix"):
            val = val.as_posix()
        # Render paths as inline code; other values stay bold
        if key in file_path_keys:
            line = f"- **{key} =** `{val}`"
        else:
            line = f"- **{key} = {val}**"
        if key in desc_map:
            line += f" – {desc_map[key]}"
        L.append(line)
    # Other (non‑path) global policies
    L.append("")
    L.append("### Rules")
    L.append("")
    for key in sorted(cfg_dict.keys()):
        if key in file_path_keys:
            continue
        val = cfg_dict[key]
        if hasattr(val, "as_posix"):
            val = val.as_posix()
        # Render paths as inline code; other values stay bold
        if key in file_path_keys:
            line = f"- **{key} =** `{val}`"
        else:
            line = f"- **{key} = {val}**"
        if key in desc_map:
            line += f" – {desc_map[key]}"
        L.append(line)
    # 2️⃣ Magic‑number thresholds
    magic_path = CFG.registry_path.parent / "magic_number_thresholds.csv"
    if magic_path.is_file():
        # Load magic‑number thresholds CSV and add any missing entries to global policies
        magic_df = pd.read_csv(magic_path, dtype=str)
        for _, row in magic_df.iterrows():
            param = str(row.get("parameter", "")).replace("|", "\\|")
            if param in cfg_dict:
                continue
            default = str(row.get("default", "")).replace("|", "\\|")
            desc = str(row.get("description", "")).replace("|", "\\|")
            L.append(f"- **{param} = {default}** – {desc}")
        L.append("")
        # Built‑in defaults merged into Other policies
        L.extend([
            "- Default sentinels (applied to all fields unless overridden): `-9, 99, 999, 9999, NA, N/A, na, unk, Unknown, ., un`.",
            "- Kind‑specific sentinel sets (see `hygiene/registry.py`): e.g., `binary` adds `9, un, refused, refused or unknown, declined, not specified`.",
            f"- Numeric bounds for `age` and `count` are taken from the `CFG` defaults (`age_max = {CFG.age_max}`, `count_max = {CFG.count_max}`) via `KIND_BOUNDS` in `registry.py`.",
            "- Column‑shift detection uses a hard‑coded note in `hygiene/checks.py` and the threshold `CFG.shift_min_hits` (already listed under global policies).",
            "",
        ])
        
    # 3️⃣ Manual overrides
    overrides_path = CFG.overrides_path
    if overrides_path.is_file():
        overrides_df = pd.read_csv(overrides_path, dtype=str)
        L.append("### Manual value overrides (from `rules/record_overrides.csv`)")
        L.append("")
        if not overrides_df.empty:
            L.append(overrides_df.to_markdown(index=False))
        else:
            L.append("_No overrides defined._")
        L.append("")

    # 5️⃣ Field‑specific policies table
    L.append("## Field‑specific policies (from `rules/field_registry.csv`)")
    L.append("")
    header = "| Field | Kind | Flags | Sentinels | Placeholders | Description |"
    separator = "|---|---|---|---|---|---|"
    L.extend([header, separator])
    for field_name in sorted(specs.keys()):
        sp = specs[field_name]
        flags = []
        if sp.deferred:
            flags.append("deferred")
        if sp.hide_values:
            flags.append("hide_values")
        if sp.reject_year:
            flags.append("reject_year")
        if sp.shift_signature:
            flags.append("shift_signature")
        if getattr(sp, "drop", False):
            flags.append("drop_column")
        flags_str = ", ".join(sorted(flags)) if flags else ""
        sentinels_str = ", ".join(sorted(sp.sentinels)) if sp.sentinels else ""
        placeholders_str = ", ".join(sorted(sp.placeholders)) if sp.placeholders else ""

        desc = sp.description or "**no description — needs clinical confirmation**"
        if sp.synonyms:
            # make the synonym mapping note more visually obvious using bold red text
            desc = f"{desc} <span style='color:#d9534f;font-weight:bold;'>synonym mapping applied</span>"
        desc = desc.replace("|", "\\|")
        row = f"| {field_name} | {KIND_PLAIN.get(sp.kind, sp.kind)} | {flags_str} | {sentinels_str} | {placeholders_str} | {desc} |"
        L.append(row)
    L.append("")
    # 6️⃣ Value‑synonym mapping note
    L.extend(
        [
            "**Value‑synonym mapping** – All raw‑to‑canonical transformations are performed according to `rules/value_synonyms.csv`.",
            "Fields that have at least one synonym entry are flagged in the table above with the note “*synonym mapping applied*”.",
            "For the full list of synonym mappings, see the CSV file directly.",
            "",
        ]
    )
    return highlight_todos("\n".join(L))


# Override the original rulebook_md with the comprehensive version
rulebook_md = _rulebook_md_full


# ------------------------------------------------------ what changed
def what_changed_md(run) -> str:
    log, ov = run.log, run.ov_report
    L = [
        "# What changed — effect of the rules",
        "",
        f"Generated {date.today()}. Counts are **cells**, not rows. Every 'removed' or 'emptied' value "
        "sits with its original in the review change log and in `review/review_worksheets/` — "
        "nothing was discarded silently.",
        "",
    ]
    if log.empty:
        return "\n".join(L + ["No rule fired on this data."])
    oc = log.assign(outcome=log.rule.map(RULE_OUTCOME).fillna("review"))
    tot = oc.outcome.value_counts()
    order = [k for k in OUTCOME_ORDER if k in tot] + [
        k for k in tot.index if k not in OUTCOME_ORDER
    ]
    L += [
        "## Where every cell ended up",
        "",
        md_table(
            pd.DataFrame([dict(outcome=k, cells=fmt_n(int(tot[k]))) for k in order])
        ),
        "",
    ]

    per = oc.groupby("field")["outcome"].agg(lambda s: dict(s.value_counts()))
    rows = [
        dict(
            field=f,
            cells_changed=fmt_n(sum(d.values())),
            top_outcomes="; ".join(
                f"{k}: {fmt_n(int(v))}"
                for k, v in sorted(d.items(), key=lambda kv: -kv[1])[:3]
            ),
        )
        for f, d in sorted(per.items(), key=lambda kv: -sum(kv[1].values()))
    ]
    L += ["## By field (most changed first)", "", md_table(pd.DataFrame(rows)), ""]
    n_applied = int((ov.status == "applied").sum()) if len(ov) else 0
    if n_applied:
        L += [
            f"## Record corrections: {fmt_n(n_applied)} cell(s) set after cleaning, per "
            "`rules/record_overrides.csv` — each with reviewer and date in `review/overrides_applied.csv`.",
            "",
        ]
    L.append(
        "The open lists for review live in the worksheets under `review/review_worksheets/`; "
        "`review/open_questions.md` says which decisions they resolve."
    )
    return highlight_todos("\n".join(L))


# ------------------------------------------------------ sign-off
def signoff_md(run) -> str:
    m = merged_questions(run).sort_values("id")
    done = m[m.status.isin(["decided", "deferred"])]
    open_ = m[~m.status.isin(["decided", "deferred"])]
    L = [
        "# Sign-off record",
        "",
        f"Generated {date.today()} from `rules/decision_log.csv` (hash `{sha12(CFG.decision_log_path)}`).",
        "",
        "## Resolved",
        "",
        (
            md_table(done[["id", "topic", "status", "decision", "decided_by", "date"]])
            if len(done)
            else "_none_"
        ),
        "",
        "## Still open",
        "",
        md_table(open_[["id", "topic", "status"]]) if len(open_) else "_none_",
        "",
        f"A release package (`hygiene_out/release/`) is produced **only** when every item above is "
        f"`decided` or `deferred` (via `python run_all.py --release`). Currently {len(open_)} of {len(m)} are open.",
        "",
    ]
    return highlight_todos("\n".join(L))


# ------------------------------------------------------ record-level worksheets (review/: has IDs)
def worksheets(run) -> dict:
    raw, clean, log, checks, flags = run.raw, run.clean, run.log, run.checks, run.flags
    IDX, rec, out_ = raw.index, run.record_id, {}
    FALSE_ = pd.Series(False, index=IDX)

    def emit(name, mask, fields, reason):
        mask = mask.fillna(False).astype(bool)
        idx = raw.index[mask]
        b = pd.DataFrame(index=idx)
        b["record_id"] = rec.loc[idx]
        b["source_line"] = idx.values + 2
        b["selection_reason"] = reason if isinstance(reason, str) else reason.loc[idx]
        for f in fields:
            if f in raw:
                b[f"{f} (raw)"] = raw.loc[idx, f]
            if f in clean:
                b[f"{f} (cleaned)"] = clean.loc[idx, f]
        for c in REVIEW_COLS:
            b[c] = ""
        out_[name] = b.reset_index(drop=True)

    sig = sorted(c for c, s in run.specs.items() if s.shift_signature)
    emit(
        "column_shift",
        flags.exclude_column_shift,
        sig,
        f"{CFG.shift_min_hits}+ shift-signature fields failed their type check (values sit in the wrong columns)",
    )

    cc = flags.case_status
    emit(
        "case_control",
        cc.isin(["conflict", "undetermined"]),
        ["control", "affection", "diag"],
        "conflict = the two case/control fields disagree; undetermined = both blank",
    )

    grp = (
        raw["duplicate_group_id"]
        if "duplicate_group_id" in raw
        else pd.Series(np.nan, index=IDX)
    )
    okg = grp.notna()

    def bad_groups(c):
        s = clean[c] if c in clean else raw[c]
        ok = okg & s.notna()
        nu = s[ok].groupby(grp[ok]).nunique()
        return set(nu[nu > 1].index)

    emit(
        "dedup",
        okg & grp.isin(bad_groups("sex") | bad_groups("yob")),
        ["duplicate_group_id", "is_representative", "deprecate", "GMID", "sex", "yob"],
        "rows in the same dedup group disagree on sex or year of birth (possible bad merge)",
    )

    def num_(c):
        return (
            pd.to_numeric(clean[c], errors="coerce")
            if c in clean
            else pd.Series(np.nan, index=IDX)
        )

    d_age = (num_("diag_yr") - num_("yob")) - num_("diag_age")
    emit(
        "diag_age",
        (d_age.abs() > 2).fillna(False),
        ["yob", "diag_yr", "diag_age"],
        "age at diagnosis off by more than 2 years from diag_yr minus yob",
    )

    sm = (
        (clean["smoking"] == "Ever smoker (unspecified)")
        if "smoking" in clean
        else FALSE_
    )
    for k in (
        "smoking_ever_no_but_detail_says_smoker",
        "smoking_ever_yes_but_detail_says_never",
    ):
        if k in checks:
            sm |= checks[k]["mask"]
    emit(
        "smoking",
        sm,
        ["smoking", "smoking_ever", "smoking_start", "smoking_stop", "nocigar_day"],
        "'Ever smoker (unspecified)' or the ever-flag contradicts the detail fields",
    )

    sg = FALSE_
    for k in (
        "surgery_yes_but_year_missing",
        "surgery_no_but_year_present",
        "surgery_before_diagnosis",
        "surgery_subtype_without_surgery",
    ):
        if k in checks:
            sg |= checks[k]["mask"]
    emit(
        "surgery",
        sg,
        ["surgery", "surgery_yr"]
        + [
            c
            for c in ("surgery_acute", "surgery_chronic", "surgery_dysplasia")
            if c in clean
        ],
        "surgery flag, year and subtypes disagree",
    )

    rc = clean["race"] if "race" in clean else pd.Series(np.nan, index=IDX)
    codey = rc.fillna("").map(
        lambda v: bool(re.fullmatch(r"\d+", v)) or (0 < len(v) <= 2)
    )
    emit(
        "race",
        codey | rc.isna(),
        ["race", "hispanic"],
        "race missing, or recorded as a code (numeric / 1-2 chars) that needs a clinical label",
    )

    vi = (
        log[
            log.rule.isin(
                ["compound_value", "placeholder_value", "year_in_category_field"]
            )
        ]
        if not log.empty
        else log
    )
    mvi = pd.Series(False, index=IDX)
    ffields = sorted(vi["field"].unique()) if len(vi) else []
    if len(vi):
        mvi.loc[vi["row"].values] = True
    emit(
        "value_issues",
        mvi,
        ffields,
        vi.groupby("row")["rule"].first() if len(vi) else "",
    )
    return out_


# ------------------------------------------------------ records_to_review (review/: source + filter columns)
FLAG_COLS = [
    "no_gmid",
    "no_gmid_duplicate_of_row_with_gmid",
    "exclude_column_shift",
    "case_conflict",
    "case_undetermined",
    "deprecate",
]


def records_to_review(run) -> pd.DataFrame:
    raw, clean, log, checks, flags = run.raw, run.clean, run.log, run.checks, run.flags
    df = raw.copy()  # the untouched SOT, all columns
    extra = pd.DataFrame(index=df.index)
    extra["record_id"] = run.record_id
    extra["no_gmid"] = flags.no_gmid
    extra["no_gmid_duplicate_of_row_with_gmid"] = (
        flags.no_gmid_duplicate_of_row_with_gmid
    )
    extra["exclude_column_shift"] = flags.exclude_column_shift
    extra["case_conflict"] = flags.case_status == "conflict"
    extra["case_undetermined"] = flags.case_status == "undetermined"
    extra["case_status"] = flags.case_status
    qc = pd.Series("", index=df.index)
    for name, c in checks.items():
        qc = (
            qc + " " + c["mask"].fillna(False).map({True: name, False: ""})
        ).str.strip()
    extra["qc_checks"] = qc
    q = (
        log[log.action == "quarantine"].groupby("row")["field"].nunique()
        if not log.empty
        else pd.Series(dtype=int)
    )
    extra["n_quarantined_fields"] = q.reindex(df.index, fill_value=0)
    return pd.concat([df, extra], axis=1)


def records_html(df: pd.DataFrame) -> str:
    cols_f = [c for c in FLAG_COLS if c in df.columns]
    n = html.escape
    head_cols = "".join(f"<th>{n(str(c))}</th>" for c in df.columns)
    rows = []
    for _, r in df.iterrows():
        attrs = " ".join(
            f'data-f{i}="{"1" if r[c] in (True, "True", 1) else ""}"'
            for i, c in enumerate(cols_f)
        )
        tds = "".join(f"<td>{n('' if pd.isna(v) else str(v))}</td>" for v in r.values)
        rows.append(
            f'<tr class="r" data-rec="{n(str(r.get("record_id", "")))}" {attrs}>{tds}</tr>'
        )
    boxes = "".join(
        f'<label><input type="checkbox" id="f{i}" onchange="apply()">{n(c)}</label> '
        for i, c in enumerate(cols_f)
    )
    js = """
function apply(){
  var on=[],i,k,j;
  for(i=0;i<FLAGS.length;i++) if(document.getElementById('f'+i).checked) on.push(i);
  var q=document.getElementById('q').value.trim().toLowerCase();
  var all=document.querySelectorAll('tr.r'), shown=0;
  for(k=0;k<all.length;k++){ var ok=on.length===0;
    for(j=0;j<on.length;j++){ if(all[k].getAttribute('data-f'+on[j])==='1'){ ok=true; break; } }
    if(ok&&q) ok=all[k].getAttribute('data-rec').toLowerCase().indexOf(q)>=0;
    all[k].style.display=ok?'':'none'; if(ok) shown++; }
  document.getElementById('c').textContent=shown+' of '+all.length+' rows';
}
"""
    return (
        f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>Records to review</title><style>"
        f"body{{font-family:-apple-system,'Segoe UI',sans-serif;margin:1rem;color:#1a1a1a}}"
        f"table{{border-collapse:collapse;font-size:.85em}}th,td{{border:1px solid #ccc;padding:.25rem .4rem}}"
        f"th{{background:#eef1f6;position:sticky;top:0}}tr.r:nth-child(even) td{{background:#f7f8fa}}"
        f"input[type=text]{{width:220px}}</style></head><body>"
        f"<h2>Records to review</h2><p>Untouched source table with a filter column per issue "
        f"({date.today()}). Untick all boxes to see every row; a row shows if <em>any</em> ticked flag is set. "
        f"<span id='c'></span></p>"
        f"<p>{boxes}</p><p>Find record: <input type='text' id='q' oninput='apply()'></p>"
        f"<table><thead><tr>{head_cols}</tr></thead><tbody>{''.join(rows)}</tbody></table>"
        f"<script>var FLAGS={list(range(len(cols_f)))};apply();</script></body></html>"
    )

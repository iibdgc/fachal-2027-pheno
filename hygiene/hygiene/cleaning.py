"""Value rules and resolvers. Nothing here knows about specific fields except via FieldSpec."""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from .config import CFG
from .registry import FieldSpec
from .util import INT_RE, is_compound, norm_key, ws_clean

EXCEL_EPOCH = pd.Timestamp("1899-12-30")
TWO_DIGIT_FIELD = "yob"
NULL_TOKENS = {
    "na",
    "n/a",
    "nan",
    "null",
    ".",
    "-",
    "--",
    "?",
    "#n/b",
    "#n/a",
    "#value!",
    "#ref!",
    "#name?",
}
GLOBAL_PLACEHOLDERS = {"value", "tbd", "todo"}
UNKNOWN_LABELS = {
    "unk",
    "unknown",
    "uknown",
    "un",
    "unspecified",
    "not specified",
    "refused or unknown",
    "unknown/unspecified",
}  # -> unknown_to_null (low), not sentinel_code
TRUE_KEYS = {"1", "y", "yes", "true", "t", "positive", "pos"}
FALSE_KEYS = {"0", "n", "no", "false", "f", "negative", "neg"}
NEVER_KEYS = {"0", "never", "n", "no", "non smoker", "never smoked"}

DECIMAL_RE = re.compile(r"^-?\d+\.\d+$")
DATE_RE = re.compile(r"^\d{1,4}([-/.])\d{1,2}\1\d{1,4}")
MONTH_RE = re.compile(
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", re.I
)
YEAR4_RE = re.compile(r"(?<!\d)(1[89]\d\d|20\d\d)(?!\d)")

# rule -> (severity, title, remedy)
RULES = {
    "blank_to_null": ("low", "Whitespace-only value", "Converted to empty"),
    "null_token": (
        "low",
        "Null-like text (NA, N/A, '.', null, #N/B)",
        "Converted to empty",
    ),
    "whitespace_trim": (
        "low",
        "Stray whitespace / odd unicode / mojibake",
        "Trimmed and normalized",
    ),
    "float_formatted_int": (
        "low",
        "Whole number stored as float (1986.0, 1.0)",
        "Converted to integer",
    ),
    "rounded_non_integer": (
        "low",
        "Decimal in integer age field",
        "Rounded to nearest integer",
    ),
    "sentinel_code": (
        "medium",
        "Legacy missing-value code (-9, 999, 9999, 0 in some fields...)",
        "Emptied; original kept in change log",
    ),
    "placeholder_value": (
        "high",
        "Placeholder text (e.g. 'value'): likely upstream export bug",
        "Emptied; fix the upstream export",
    ),
    "variant_merge": (
        "low",
        "Case/spelling/punctuation variants of one category",
        "Merged to canonical label",
    ),
    "compound_value": (
        "medium",
        "Several values packed in one cell (; | ,)",
        "NOT auto-changed: decide split / primary / multi-value field",
    ),
    "excel_serial_to_year": (
        "medium",
        "Excel date serial in a year field",
        "Converted to calendar year",
    ),
    "date_string_to_year": (
        "medium",
        "Full date in a year field",
        "Reduced to 4-digit year",
    ),
    "year_in_non_year_field": (
        "high",
        "Calendar year in an age/count field",
        "Emptied + quarantined (likely misplaced year)",
    ),
    "excel_serial_in_nonyear_field": (
        "high",
        "Excel date serial in a non-year field",
        "Emptied + quarantined",
    ),
    "date_string_in_non_date_field": (
        "high",
        "Date string in a non-date field",
        "Emptied + quarantined",
    ),
    "out_of_range": ("high", "Outside plausible range", "Emptied + quarantined"),
    "non_integer_value": (
        "medium",
        "Decimal where integer expected",
        "Emptied + quarantined",
    ),
    "compound_or_text_value": (
        "high",
        "Free text / multi-value string in numeric field",
        "Emptied + quarantined",
    ),
    "unrecognized_binary": (
        "high",
        "Value not interpretable as yes/no",
        "Emptied + quarantined",
    ),
    "approved_map": ("info", "Remapped via approved mapping file", "Applied"),
    "approved_null": ("info", "Nulled via approved mapping file", "Applied"),
    "unknown_to_null": (
        "low",
        "Unknown/unspecified label (incl. UN, Refused or Unknown)",
        "Emptied (binary/numeric: always; category: unknown_policy)",
    ),
    "year_in_category_field": (
        "high",
        "Year or note inside a category field",
        "Emptied + quarantined",
    ),
    "text_to_zero": ("low", "'NO' in a count field", "Converted to 0"),
    "two_digit_year_expanded": (
        "medium",
        "Two-digit year of birth",
        "Expanded to 19xx",
    ),
}
LOG_COLS = [
    "row",
    "field",
    "old",
    "new",
    "rule",
    "action",
]  # action: ok|normalize|convert|null|quarantine|flag


def global_category_synonyms() -> dict:
    tgt = None if CFG.unknown_policy == "null" else "Unknown"
    return {
        k: tgt
        for k in (
            "unk",
            "unknown",
            "uknown",
            "unspecified",
            "not specified",
            "unknown/unspecified",
        )
    }


def load_approved():
    p = CFG.approved_map_path
    if not p.exists():
        raise FileNotFoundError(f"Approved map not found: {p.resolve()}")
    df = pd.read_csv(p, dtype=str, keep_default_na=False)
    out = {}
    for r in df.itertuples(index=False):
        canon = r.approved_canonical.strip()
        if canon:
            out[(r.field, r.raw_value)] = canon   # keep "__NULL__" as a string
    return out


# ------------------------------------------------------------------ resolvers: raw -> (new_or_None, rule, action)
def pre(raw, sent, ph):
    v = ws_clean(raw)
    lk = v.lower()
    if INT_RE.match(lk):
        lk = re.sub(r"\.0+$", "", lk)  # '0.0' -> '0', '-9.0' -> '-9'
    if v == "":
        return v, (None, "blank_to_null", "null")
    if lk in NULL_TOKENS:
        return v, (None, "null_token", "null")
    if lk in sent:
        return v, (
            None,
            "unknown_to_null" if lk in UNKNOWN_LABELS else "sentinel_code",
            "null",
        )
    if lk in ph:
        return v, (None, "placeholder_value", "null")
    return v, None


def _sets(spec: FieldSpec):
    return {x.lower() for x in spec.sentinels}, {
        x.lower() for x in GLOBAL_PLACEHOLDERS | spec.placeholders
    }


def simple_resolver(spec):
    sent, ph = _sets(spec)

    def r(raw):
        if spec.kind == "derived":
            return raw, "ok", "ok"
        v, early = pre(raw, sent, ph)
        if early:
            return early
        return (
            v,
            ("ok" if v == raw else "whitespace_trim"),
            ("ok" if v == raw else "normalize"),
        )

    return r


def binary_resolver(spec):
    sent, ph = _sets(spec)
    syn = {
        **{k: "1" for k in TRUE_KEYS},
        **{k: "0" for k in FALSE_KEYS},
        **spec.synonyms,
    }

    def r(raw):
        v, early = pre(raw, sent, ph)
        if early:
            return early
        key = norm_key(v)
        if INT_RE.match(key):
            key = str(int(float(key)))
        new = syn.get(key)
        if new is None:
            return None, "unrecognized_binary", "quarantine"
        if new == raw:
            return new, "ok", "ok"
        rule = (
            "float_formatted_int" if (INT_RE.match(v) and "." in v) else "variant_merge"
        )
        return new, rule, "normalize"

    return r


def bool_text_resolver(spec):
    sent, ph = _sets(spec)

    def r(raw):
        v, early = pre(raw, sent, ph)
        if early:
            return early
        k = norm_key(v)
        new = "True" if k in TRUE_KEYS else "False" if k in FALSE_KEYS else None
        if new is None:
            return None, "unrecognized_binary", "quarantine"
        return (new, "ok", "ok") if new == raw else (new, "variant_merge", "normalize")

    return r


def category_resolver(spec, s, approved):
    sent, ph = _sets(spec)
    counts = {}
    for raw_v, n in s.dropna().value_counts().items():
        v, early = pre(raw_v, sent, ph)
        if early is None:
            counts[v] = counts.get(v, 0) + int(n)
    groups = {}
    for v, n in counts.items():
        groups.setdefault(norm_key(v), []).append((v, n))
    syn = {**global_category_synonyms(), **spec.synonyms}
    canon, rows = {}, []
    for key, variants in groups.items():
        variants.sort(
            key=lambda t: (t[0].islower(), -t[1], t[0])
        )  # prefer properly-cased variant
        target, basis = (
            (syn[key], "synonym")
            if key in syn
            else (variants[0][0], "most_frequent_variant")
        )
        canon[key] = target
        for v, n in variants:
            rows.append(
                dict(
                    field=spec.name,
                    variant=v,
                    n_rows=n,
                    canonical="__NULL__" if target is None else target,
                    basis=basis,
                    n_variants=len(variants),
                )
            )

    def r(raw):
        v, early = pre(raw, sent, ph)
        if early:
            return early
        a = approved.get((spec.name, v))
        if a is not None:
            if a == "__NULL__":
                return None, "approved_null", "null"
            return (a, "ok", "ok") if a == raw else (a, "approved_map", "normalize")
        if spec.reject_year and YEAR4_RE.search(v):
            return None, "year_in_category_field", "quarantine"
        target = canon[norm_key(v)]
        if target is None:
            return None, "unknown_to_null", "null"
        if is_compound(v):
            return target, "compound_value", "flag"
        if target == raw:
            return target, "ok", "ok"
        if target == v:
            return target, "whitespace_trim", "normalize"
        return target, "variant_merge", "normalize"

    return r, rows


def numeric_resolver(spec):
    sent, ph = _sets(spec)
    kind, lo, hi = spec.kind, spec.min_value, spec.max_value
    is_year = kind == "year"

    def classify(n):
        yr = CFG.year_lo <= n <= CFG.current_year
        ser = CFG.serial_lo <= n <= CFG.serial_hi
        if is_year:
            return "ok" if yr else ("excel_serial_to_year" if ser else "out_of_range")
        if lo <= n <= hi:
            return "ok"
        if yr:
            return "year_in_non_year_field"
        if ser:
            return "excel_serial_in_nonyear_field"
        return "out_of_range"

    def r(raw):
        v, early = pre(raw, sent, ph)
        if early:
            return early
        if kind == "count" and norm_key(v) in {"no", "none"}:
            return "0", "text_to_zero", "convert"
        if (
            spec.name == TWO_DIGIT_FIELD
            and CFG.two_digit_yob_to_19xx
            and re.fullmatch(r"([2-9]\d)(\.0+)?", v)
        ):
            return str(1900 + int(float(v))), "two_digit_year_expanded", "convert"
        is_int = bool(INT_RE.match(v))
        if is_int or (DECIMAL_RE.match(v) and kind in ("age", "count")):
            n = int(round(float(v)))
            rule = classify(n)
            if rule == "ok":
                new = str(n)
                if new == raw:
                    return new, "ok", "ok"
                if not is_int:
                    return new, "rounded_non_integer", "normalize"
                if "." in v:
                    return new, "float_formatted_int", "normalize"
                return new, "whitespace_trim", "normalize"
            if rule == "excel_serial_to_year":
                y = (EXCEL_EPOCH + pd.Timedelta(days=n)).year
                if CFG.year_lo <= y <= CFG.current_year:
                    return str(y), rule, "convert"
                return None, "out_of_range", "quarantine"
            return None, rule, "quarantine"
        if DATE_RE.match(v) or (MONTH_RE.search(v) and re.search(r"\d", v)):
            if is_year:
                yrs = set(YEAR4_RE.findall(v))
                if (
                    len(yrs) == 1
                    and CFG.year_lo <= int(next(iter(yrs))) <= CFG.current_year
                ):
                    return next(iter(yrs)), "date_string_to_year", "convert"
                return None, "compound_or_text_value", "quarantine"
            return None, "date_string_in_non_date_field", "quarantine"
        if DECIMAL_RE.match(v):
            return None, "non_integer_value", "quarantine"
        return None, "compound_or_text_value", "quarantine"

    return r


def make_resolver(spec, s, approved):
    if spec.kind in ("category", "group_key"):
        return category_resolver(spec, s, approved)
    if spec.kind == "binary":
        return binary_resolver(spec), []
    if spec.kind == "bool_text":
        return bool_text_resolver(spec), []
    if spec.kind in ("year", "age", "count"):
        return numeric_resolver(spec), []
    return simple_resolver(spec), []


def apply_resolver(s, resolver, col):
    nn = s.dropna()
    if nn.empty:
        return s.copy(), pd.DataFrame(columns=LOG_COLS)
    m = {u: resolver(u) for u in nn.unique()}
    news = [m[x][0] for x in nn]
    rules = np.array([m[x][1] for x in nn])
    acts = np.array([m[x][2] for x in nn])
    new = s.copy().astype(object)
    new.loc[nn.index] = [np.nan if x is None else x for x in news]
    mask = rules != "ok"
    log = pd.DataFrame(
        {
            "row": nn.index[mask],
            "field": col,
            "old": nn.values[mask],
            "new": new.loc[nn.index][mask].values,
            "rule": rules[mask],
            "action": acts[mask],
        }
    )
    return new, log


def clean_table(df, specs, approved=None):
    approved = approved or {}
    out = df.copy().astype(object)
    logs, clusters = [], []
    for col in df.columns:
        resolver, crow = make_resolver(specs[col], df[col], approved)
        out[col], lg = apply_resolver(df[col], resolver, col)
        logs.append(lg)
        clusters += crow
    logs = [l for l in logs if not l.empty]
    log = pd.concat(logs, ignore_index=True) if logs else pd.DataFrame(columns=LOG_COLS)
    return out, log, pd.DataFrame(clusters)

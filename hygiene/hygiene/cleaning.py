"""Value rules and resolvers. Nothing here knows about specific fields except via FieldSpec."""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from .config import CFG
from .registry import FieldSpec
from .util import INT_RE, is_compound, norm_key, ws_clean

# ---------------------------------------------------------------------------
# Field‑specific hooks registry
# ---------------------------------------------------------------------------
# Map a field name to a custom resolver factory. The factory receives the
# ``FieldSpec`` for the field, the column ``Series`` (for any frequency‑based
# logic) and the approved‑mapping dict, and returns a ``(resolver, rows)`` pair
# compatible with the existing ``make_resolver`` contract.
#
# New field‑specific rules should be added here without touching the generic
# resolver logic.
FIELD_HOOKS: dict[str, callable] = {}

def _dis_behavior_hook(spec, s, approved):
    """Resolver for the ``dis_behavior`` field.

    It first applies the standard *category* resolver (synonym merging,
    unknown handling, etc.) and then enforces three additional syntactic
    rules:

    1. Trim trailing periods.
    2. Upper‑case any ``A``, ``B`` or ``L`` characters; lower‑case ``p``.
    3. Ensure a space follows commas and semicolons.

    The extra transformation reports the rule name ``dis_behavior_syntax``
    when it changes the value.
    """
    # Use the existing category resolver for the bulk of the work.
    base_resolver, rows = category_resolver(spec, s, approved)

    def resolver(raw):
        new, rule, action = base_resolver(raw)
        if new is None:
            return None, rule, action
        # 1. Trim trailing periods.
        v = new.rstrip('.')
        # 2. Remove unwanted punctuation characters ; ( ) ? and .
        v = re.sub(r"[;().?:/]", "", v)
        # 2b. Remove the literal string "ou" (case‑insensitive).
        v = re.sub(r"ou", "", v, flags=re.IGNORECASE)
        # 3. Case adjustments for A, B, L (upper) and p (lower).
        def _case_fix(m):
            ch = m.group(0)
            if ch.lower() in {"a", "b", "l"}:
                return ch.upper()
            if ch.lower() == "p":
                return ch.lower()
            return ch
        v = re.sub(r"[ablp]", _case_fix, v, flags=re.IGNORECASE)
        # 4. Convert commas to spaces (comma‑delimited → space‑delimited).
        v = re.sub(r"\s*,\s*", " ", v)
        # 5. Remove stray B or L tokens that are not followed by an integer.
        v = re.sub(r"(?i)[BL](?!\d)", "", v)
        # 6. Trim '+' and '-' unless they directly follow a 'p' (case‑insensitive).
        v = re.sub(r"(?<!p)[\+\-]", "", v, flags=re.IGNORECASE)
        # 7. Ensure a space before any A, B, L, or p that is not at the start.
        v = re.sub(r"(?<!^)(?<!\s)([ABLp])", r" \1", v)
        # 8. Collapse any remaining multiple spaces into a single space delimiter.
        v = re.sub(r"\s+", " ", v).strip()
        # -------------------------------------------------- 9. Deduplicate according to the temporary decision‑tree
        # Split into tokens (already space‑delimited).
        tokens = v.split()
        # Apply per‑token synonyms for dis_behavior (handles cases where a token like B3200 appears inside a composite string)
        # norm_key is used for case‑insensitive matching.
        tokens = [spec.synonyms.get(norm_key(tok), tok) for tok in tokens]
        # Containers for best candidates.
        best_B = None  # (token, int)
        best_A = None  # (token, int) – optional, kept for completeness
        best_p = None  # (token, sign) where sign is '' or '+' or '-'
        L_candidates = []  # list of (token, int)
        others = []  # any token that does not match the four patterns – keep for later.

        B_pat = re.compile(r"^B(\d+)$", re.I)
        L_pat = re.compile(r"^L(\d+)$", re.I)
        P_pat = re.compile(r"^p([+-]?)$", re.I)
        A_pat = re.compile(r"^A(\d+)$", re.I)

        for tok in tokens:
            m = B_pat.match(tok)
            if m:
                val = int(m.group(1))
                if best_B is None or val > best_B[1]:
                    best_B = (tok, val)
                continue
            m = L_pat.match(tok)
            if m:
                val = int(m.group(1))
                L_candidates.append((tok, val))
                continue
            m = P_pat.match(tok)
            if m:
                sign = m.group(1)  # '' , '+' , '-' or '0'
                # Normalize p token according to new rules
                if sign == "":
                    # no sign – add '+'
                    tok = "p+"
                    sign = "+"
                elif sign == "0":
                    # replace trailing 0 with '-'
                    tok = "p-"
                    sign = "-"
                # Prefer the token that has a '+' sign.
                if best_p is None:
                    best_p = (tok, sign)
                elif sign == '+' and best_p[1] != '+':
                    best_p = (tok, sign)
                # If no '+' encountered, the first plain "p" (or "p-") stays.
                continue
            m = A_pat.match(tok)
            if m:
                val = int(m.group(1))
                if best_A is None or val > best_A[1]:
                    best_A = (tok, val)
                continue
            # Anything else – preserve order but move to the end later.
            others.append(tok)

        # Resolve L values according to the rule description.
        L_final = []
        # Keep all L4 tokens.
        L4_tokens = [t for t, v in L_candidates if v == 4]
        L_final.extend(L4_tokens)
        # Among L1‑L3 keep the highest integer (if any exist).
        L_1_3 = [(t, v) for t, v in L_candidates if 1 <= v <= 3]
        if L_1_3:
            best_L_1_3 = max(L_1_3, key=lambda x: x[1])
            L_final.append(best_L_1_3[0])
        # Remove possible duplicates (e.g., if L4 also happened to be the highest among 1‑3).
        L_final = list(dict.fromkeys(L_final))

        # Assemble final token list respecting the required order: A, L, B, p, then others.
        final_tokens = []
        if best_A:
            final_tokens.append(best_A[0])
        final_tokens.extend(L_final)
        if best_B:
            final_tokens.append(best_B[0])
        if best_p:
            final_tokens.append(best_p[0])
        # Append any non‑standard tokens at the end, preserving their original order.
        final_tokens.extend(others)

        # --------------------------------------------------
        # Additional trimming: remove any A, L, or p tokens (including their numeric suffixes)
        # and nullify simple numeric values or the string "No".
        # Tokens are case‑insensitive.
        filtered = []
        for t in final_tokens:
            # Drop tokens that start with A, L, or p (e.g., A2, L3, p+, p-)
            if re.match(r'^[ALP]', t, re.I):
                continue
            # Drop tokens that are exactly 0‑4 or "No"
            if t.isdigit() and t in {"0", "1", "2", "3", "4"}:
                continue
            if t.lower() == "no":
                continue
            filtered.append(t)
        v = " ".join(filtered)
        if v != new:
            extra_rule = "dis_behavior_dedup"
            extra_action = "normalize"
            final_rule = rule if rule != "ok" else extra_rule
            final_action = action if action != "ok" else extra_action
            return v, final_rule, final_action
        return new, rule, action

    return resolver, rows

# Register the hook.
FIELD_HOOKS["dis_behavior"] = _dis_behavior_hook



# ---------------------------------------------------------------------------
# race_other field‑specific hook
# ---------------------------------------------------------------------------

def _race_other_hook(spec, s, approved):
    """Resolver for the ``race_other`` field.

    This hook implements a lightweight, syntax‑focused harmonisation:
    1️⃣ Collapse whitespace (via ``ws_clean``).
    2️⃣ Convert decimal or percent weights to ``n/d`` fractions (e.g. ``0.5`` → ``1/2``, ``25%`` → ``1/4``).
    3️⃣ Split on any of `, ; : / &` or the word ``and`` (case‑insensitive).
    4️⃣ Move any detected fraction to the front of its component.
    5️⃣ Apply per‑token synonym mappings from ``rules/value_synonyms.csv``.
    6️⃣ Sort components by fraction (largest first) then alphabetically.
    7️⃣ **No validation** on the sum of fractions – rows may contain any combination of weighted and unweighted descriptors.
    8️⃣ Return a Title‑cased, comma‑space‑joined string.
    """
    # Use the generic category resolver for sentinel/placeholder handling etc.
    base_resolver, rows = category_resolver(spec, s, approved)

    def resolver(raw):
        # Run the generic resolver first; if it decides to null/quarantine, keep that.
        new, rule, action = base_resolver(raw)
        if new is None:
            return None, rule, action

        # -------------------------------------------------- Step 1: clean whitespace, strip stray quotes, separate attached numbers, and tidy parentheses
        v = ws_clean(new)
        # Remove stray quotes and surrounding punctuation
        v = v.replace('"', '').replace("'", '')
        v = v.strip('"\'.,;: ')
        # Insert spaces between digits and letters (e.g., "2Asian" → "2 Asian", "Asian2" → "Asian 2")
        v = re.sub(r"(?<=\d)(?=[A-Za-z])", " ", v)
        v = re.sub(r"(?<=[A-Za-z])(?=\d)", " ", v)
        # Collapse any multiple spaces
        v = re.sub(r"\s+", " ", v).strip()
        # Remove parentheses that only enclose a fraction, e.g., "(1/4)" → "1/4"
        v = re.sub(r"\(\s*(\d+/\d+)\s*\)", r"\1", v)
        # Drop any stray parentheses left over
        v = v.replace('(', '').replace(')', '')

        # -------------------------------------------------- Step 2: bring decimal/percent weights to fraction form
        from fractions import Fraction
        def to_fraction(num_str: str) -> str:
            if num_str.endswith('%'):
                num = float(num_str.rstrip('%')) / 100.0
            else:
                num = float(num_str)
            frac = Fraction(num).limit_denominator(100)
            return f"{frac.numerator}/{frac.denominator}"
        # Replace percentages and decimals that appear as separate tokens.
        # Replace only decimals (containing a dot) or percentages (ending with %).
        # This avoids turning a bare integer like "1" into "1/1".
        v = re.sub(r"(?<!\d)(\d*\.\d+%?|\d+%)(?=\s|$)", lambda m: to_fraction(m.group(1)), v)

        # -------------------------------------------------- Step 3: split into components
        # Split on delimiters but keep slashes that are part of fractions (digit/ digit)
        comps = re.split(r"[,:;\&]|(?<!\d)/(?!\d)|\band\b", v, flags=re.I)
        cleaned_comps = []
        fractions = []
        for comp in comps:
            comp = comp.strip()
            if not comp:
                continue
            # -------------------------------------------------- Step 4: handle multiple fraction‑descriptor pairs in one component
            # Find all "fraction descriptor" occurrences (e.g., "1/2 Cauc 1/2 Hisp")
            pairs = re.findall(r"(\d+/\d+)\s*([^\d/]+?)(?=\s*\d+/\d+|$)", comp)
            if pairs:
                for frac, desc in pairs:
                    desc = desc.strip().replace('(', '').replace(')', '')
                    cleaned = f"{frac} {desc}".strip()
                    cleaned_comps.append(cleaned)
                    fractions.append(frac)
                continue
            # -------------------------------------------------- Step 4: bring fraction to the front if present (single case)
            frac_match = re.search(r"(\d+/\d+)", comp)
            if frac_match:
                frac = frac_match.group(1)
                desc = re.sub(r"\d+/\d+", "", comp).strip().replace('(', '').replace(')', '')
                cleaned = f"{frac} {desc}".strip()
                cleaned_comps.append(cleaned)
                fractions.append(frac)
            else:
                cleaned_comps.append(comp)

        # -------------------------------------------------- Step 5: per‑token synonym mapping (including stray parenthesis cleanup)
        final_comps = []
        for comp in cleaned_comps:
            parts = comp.split(maxsplit=1)
            if len(parts) == 2:
                frac, desc = parts
                desc_key = norm_key(desc)
                desc_canonical = spec.synonyms.get(desc_key, desc)
                final_comps.append(f"{frac} {desc_canonical}".strip())
            else:
                final_comps.append(comp)

        # -------------------------------------------------- Step 5b: clean any stray parentheses around fractions in final components
        final_comps = [re.sub(r'\(\s*(\d+/\d+)\s*\)', r'\1', comp) for comp in final_comps]
        final_comps = [comp.replace('(','').replace(')','') for comp in final_comps]

        # -------------------------------------------------- Step 6: sort components by fraction then alphabetically
        def frac_value(f: str) -> float:
            if '/' in f:
                num, den = map(int, f.split('/') )
                return num / den
            return 0.0
        def sort_key(comp: str):
            parts = comp.split(maxsplit=1)
            if len(parts) == 2:
                frac, desc = parts
                return (-frac_value(frac), desc.lower())
            return (float('inf'), comp.lower())
        final_comps.sort(key=sort_key)

        # -------------------------------------------------- Assemble final string (Title Case)
        out = ", ".join(final_comps).title()

        final_rule = rule if rule != "ok" else "race_other_normalized"
        return out, final_rule, "normalize"

    return resolver, rows

# Register the hook.
FIELD_HOOKS["race_other"] = _race_other_hook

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
    "case_control_definition": (
        "low",
        "Derive affection/control from disease indicators",
        "Set affection='Affected', control=0",
    ),
    "diag_age_derivation": (
        "low",
        "Derive diag_age from diag_yr and yob",
        "Replace diag_age where derived",
    ),
    "surgery_flag_fix": (
        "low",
        "Set surgery=1 when subtype flags indicate surgery",
        "Update surgery flag",
    ),
    "diag_yr_derivation": ("low", "Derive diag_yr from yob + diag_age when yob > diag_yr", "Update diag_yr with derived value"),
    "dis_behavior_syntax": ("low", "dis_behavior field syntax", "Normalized"),
    "dis_behavior_dedup": ("low", "dis_behavior deduplication", "Normalized"),
    "dis_behavior_consistency": ("low", "dis_behavior consistency enforcement", "Normalized"),
    "race_other_normalized": ("info", "race_other normalized", "Applied"),
    "smoking_ever_derivation": ("low", "Derive smoking_ever from smoking and detail fields", "Update smoking_ever with derived value"),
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
    """Return an empty approved‑mapping dict.

    All normalisations are now handled via ``value_synonyms.csv``. The function
    remains for compatibility but always returns an empty mapping.
    """
    return {}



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
    # Check for a field‑specific hook before falling back to the generic logic.
    if spec.name in FIELD_HOOKS:
        return FIELD_HOOKS[spec.name](spec, s, approved)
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


def _clean_table_base(df, specs, approved=None):
    """Original per‑column cleaning without cross‑field adjustments."""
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


def expand_two_digit_yob(df):
    """Expand two‑digit year of birth values (e.g., "85" → 1985).

    This runs before generic numeric cleaning, which would otherwise flag the
    two‑digit entry as out‑of‑range. Returns the modified DataFrame and a log
    DataFrame using ``LOG_COLS``.
    """
    fix_logs = []
    if "yob" in df.columns:
        mask = df["yob"].astype(str).str.fullmatch(r"[2-9]\d")
        rows = df.index[mask]
        for row in rows:
            old = df.at[row, "yob"]
            new_val = int(old) + 1900
            new_str = str(new_val)
            df.at[row, "yob"] = new_str
            fix_logs.append({"row": row, "field": "yob", "old": old, "new": new_str, "rule": "two_digit_year_expanded", "action": "convert"})
    fix_log = pd.DataFrame(fix_logs, columns=LOG_COLS) if fix_logs else pd.DataFrame(columns=LOG_COLS)
    return df, fix_log

def apply_crossfield_fixes(df, specs):
    """Apply deterministic cross‑field fixes based on open_items issues.

    Parameters
    ----------
    df : pandas.DataFrame
        Cleaned DataFrame after per‑column resolvers.
    specs : dict[str, FieldSpec]
        Registry of field specifications (needed for type checking).

    Returns
    -------
    df_fixed : pandas.DataFrame
        DataFrame with additional modifications.
    fix_log : pandas.DataFrame
        Log of changes using the same schema as other resolver logs.
    """
    fix_logs = []
    # ---------- ID 2: case vs control definition ----------
    case_cols = [
        "diag",
        "surgery",
        "dis_behavior",
        "dis_loc_ileal",
        "dis_loc_colorectal",
        "dis_loc_proctitis",
        "dis_loc_left",
        "dis_loc_extensive",
    ]
    if all(col in df.columns for col in case_cols):
        positive = pd.Series(False, index=df.index)
        for col in case_cols:
            if df[col].dtype.kind in "biu":
                positive |= (df[col] == 1)
            else:
                positive |= df[col].notna() & (df[col] != "Unaffected")
        rows = df.index[positive]
        for row in rows:
            if "affection" in df.columns:
                old_aff = df.at[row, "affection"]
                if old_aff != "Affected":
                    df.at[row, "affection"] = "Affected"
                    fix_logs.append({"row": row, "field": "affection", "old": old_aff, "new": "Affected", "rule": "case_control_definition", "action": "normalize"})
            if "control" in df.columns:
                old_ctrl = df.at[row, "control"]
                if old_ctrl != 0:
                    df.at[row, "control"] = 0
                    fix_logs.append({"row": row, "field": "control", "old": old_ctrl, "new": 0, "rule": "case_control_definition", "action": "normalize"})
    # ---------- ID 4: diag_age derivation ----------
    if {"diag_age", "diag_yr", "yob"}.issubset(df.columns):
        derived = pd.to_numeric(df["diag_yr"], errors='coerce') - pd.to_numeric(df["yob"], errors='coerce')
        valid = derived.between(0, 110)
        rows = df.index[valid]
        for row in rows:
            old = df.at[row, "diag_age"]
            new_val = int(derived.at[row])
            if pd.isna(old) or old != new_val:
                df.at[row, "diag_age"] = new_val
                fix_logs.append({"row": row, "field": "diag_age", "old": old, "new": new_val, "rule": "diag_age_derivation", "action": "normalize"})
    # ---------- ID 4b: diag_yr derivation from yob + diag_age ----------
    if {"diag_yr", "diag_age", "yob"}.issubset(df.columns):
        # Compute diag_yr where yob > diag_yr using yob + diag_age
        yob_vals = pd.to_numeric(df["yob"], errors='coerce')
        diag_yr_vals = pd.to_numeric(df["diag_yr"], errors='coerce')
        age_vals = pd.to_numeric(df["diag_age"], errors='coerce')
        mask = (yob_vals.notna()) & (diag_yr_vals.notna()) & (age_vals.notna()) & (yob_vals > diag_yr_vals)
        rows = df.index[mask]
        for row in rows:
            old = df.at[row, "diag_yr"]
            new_val = int(yob_vals.at[row] + age_vals.at[row])
            if old != new_val:
                df.at[row, "diag_yr"] = new_val
                fix_logs.append({"row": row, "field": "diag_yr", "old": old, "new": new_val, "rule": "diag_yr_derivation", "action": "normalize"})
    # ---------- ID 6: surgery flag from subtypes ----------
    if {"surgery", "surgery_acute", "surgery_dysplasia", "surgery_chronic", "surgery_yr"}.issubset(df.columns):
        surg = pd.to_numeric(df["surgery"], errors='coerce')
        acute = pd.to_numeric(df["surgery_acute"], errors='coerce')
        dys = pd.to_numeric(df["surgery_dysplasia"], errors='coerce')
        chron = pd.to_numeric(df["surgery_chronic"], errors='coerce')
        yr = pd.to_numeric(df["surgery_yr"], errors='coerce')
        rows = df.index[(surg == 0) & ((acute == 1) | (dys == 1) | (chron == 1) | (yr.notna() & yr != 0))]
        for row in rows:
            old = df.at[row, "surgery"]
            df.at[row, "surgery"] = 1
            fix_logs.append({"row": row, "field": "surgery", "old": old, "new": 1, "rule": "surgery_flag_fix", "action": "normalize"})
    # ---------- ID A5: smoking_ever derivation ----------
    if {"smoking_ever", "smoking", "smoking_start", "smoking_stop", "nocigar_day"}.issubset(df.columns):
        smk = df["smoking"].astype(str).str.strip().str.lower()
        start = pd.to_numeric(df["smoking_start"], errors='coerce')
        stop = pd.to_numeric(df["smoking_stop"], errors='coerce')
        nocig = pd.to_numeric(df["nocigar_day"], errors='coerce')
        # Condition: smoking == 'no' and all details blank/zero -> ever = 0
        cond_no = (smk == 'no') & ( (start.isna() | (start == 0)) & (stop.isna() | (stop == 0)) & (nocig.isna() | (nocig == 0)) )
        rows_no = df.index[cond_no]
        for row in rows_no:
            old = df.at[row, "smoking_ever"]
            if old != 0:
                df.at[row, "smoking_ever"] = 0
                fix_logs.append({"row": row, "field": "smoking_ever", "old": old, "new": 0, "rule": "smoking_ever_derivation", "action": "normalize"})
        # Condition: smoking in {'ex-smoker','yes'} OR any detail >0 -> ever = 1
        cond_yes = smk.isin(['ex-smoker', 'yes']) | ( (start > 0) | (stop > 0) | (nocig > 0) )
        rows_yes = df.index[cond_yes]
        for row in rows_yes:
            old = df.at[row, "smoking_ever"]
            if old != 1:
                df.at[row, "smoking_ever"] = 1
                fix_logs.append({"row": row, "field": "smoking_ever", "old": old, "new": 1, "rule": "smoking_ever_derivation", "action": "normalize"})
    # ---------- ID A6: two‑digit year of birth expansion ----------
    if "yob" in df.columns:
        mask = df["yob"].astype(str).str.fullmatch(r"[2-9]\d")
        rows = df.index[mask]
        for row in rows:
            old = df.at[row, "yob"]
            new_val = int(old) + 1900
            new_str = str(new_val)
            df.at[row, "yob"] = new_str
            fix_logs.append({"row": row, "field": "yob", "old": old, "new": new_str, "rule": "two_digit_year_expanded", "action": "convert"})
    fix_log = pd.DataFrame(fix_logs, columns=LOG_COLS) if fix_logs else pd.DataFrame(columns=LOG_COLS)
    return df, fix_log
def clean_table(df, specs, approved=None):
    """Clean table with per‑column resolvers then apply cross‑field fixes.

    Two‑digit year of birth expansion is applied before per‑column cleaning because
    the generic numeric resolver would otherwise quarantine the raw two‑digit
    value. The remaining cross‑field fixes (case/control, diag_age, surgery flag)
    are applied after column‑wise cleaning.
    """
    # 1. Expand two‑digit YOB early (raw values)
    df_expanded, yob_log = expand_two_digit_yob(df)
    # 2. Per‑column cleaning on the expanded frame
    out_df, log, clusters = _clean_table_base(df_expanded, specs, approved)
    # 3. Apply remaining deterministic cross‑field adjustments (excluding YOB)
    out_df, fix_log = apply_crossfield_fixes(out_df, specs)
    # 4. Combine logs (YOB + per‑column + cross‑field)
    combined_log = pd.concat([log, fix_log, yob_log], ignore_index=True) if not log.empty else pd.concat([fix_log, yob_log], ignore_index=True)
    return out_df, combined_log, clusters



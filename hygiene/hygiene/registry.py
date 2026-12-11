"""Field registry: per-field rules come from field_registry.csv and value_synonyms.csv, not from code."""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .config import CFG
from .util import norm_key

KINDS = {"identifier", "group_key", "category", "binary", "bool_text", "pipeline_text",
         "year", "age", "count", "free_text", "derived"}
FLAGS = {"deferred", "hide_values", "reject_year", "shift_signature", "drop_column"}
REG_COLS = ["field", "kind", "privacy", "flags", "sentinels", "placeholders", "owner", "description", "note"]

DEFAULT_SENTINELS = {"-9", "99", "999", "9999", "NA", "N/A", "na", "unk", "Unknown", ".", "un"}
_NUM = {"999", "9999", "-9", "un"}
KIND_SENTINELS = {
    "year": DEFAULT_SENTINELS,
    "age": _NUM,
    "count": _NUM,
    "binary": DEFAULT_SENTINELS | {"9", "un", "refused", "refused or unknown", "declined", "not specified"},
    "category": {"-9", "99", "999", "9999"},
    "group_key": {"-9", "99", "999", "9999"},
}
KIND_BOUNDS = {"age": (0, CFG.age_max), "count": (0, CFG.count_max)}


@dataclass
class FieldSpec:
    name: str
    kind: str
    sentinels: set = field(default_factory=set)
    placeholders: set = field(default_factory=set)
    min_value: int | None = None
    max_value: int | None = None
    synonyms: dict = field(default_factory=dict)
    privacy_class: str = "standard"
    classified: bool = True          # False: not in the registry, typed by cardinality
    description: str = ""
    note: str = ""
    owner: str = ""
    deferred: bool = False           # still cleaned, but left out of summaries and decisions
    hide_values: bool = False        # share-safe: never list this field's levels
    reject_year: bool = False        # a 4-digit year inside this category field is an error
    shift_signature: bool = False    # counts toward suspected_column_shift
    drop: bool = False               # column will be omitted from all outputs


def load_registry(path=None) -> pd.DataFrame:
    reg = pd.read_csv(path or CFG.registry_path, dtype=str, keep_default_na=False)
    missing = set(REG_COLS) - set(reg.columns)
    if missing:
        raise ValueError(f"field_registry.csv is missing columns: {sorted(missing)}")
    if reg["field"].duplicated().any():
        raise ValueError(f"duplicate registry rows: {reg.loc[reg.field.duplicated(), 'field'].tolist()}")
    bad = set(reg["kind"]) - KINDS
    if bad:
        raise ValueError(f"unknown kind(s) in registry: {sorted(bad)}")
    for f in reg["flags"]:
        unknown = {x for x in f.split("+") if x} - FLAGS
        if unknown:
            raise ValueError(f"unknown flag(s) in registry: {sorted(unknown)}")
    return reg.set_index("field")


def load_synonyms(path=None) -> dict:
    s = pd.read_csv(path or CFG.synonyms_path, dtype=str, keep_default_na=False)
    out: dict = {}
    for r in s.itertuples():
        # Normalise the raw key using the same routine applied during cleaning.
        cleaned_key = norm_key(r.key)
        out.setdefault(r.field, {})[cleaned_key] = r.canonical.strip()
    return out


def _sentinels(cell: str, base: set) -> set:
    """'' -> kind default; '+a|b' -> default plus a, b; 'a|b' -> exactly a, b."""
    cell = cell.strip()
    if not cell:
        return set(base)
    items = {x.strip() for x in cell.lstrip("+").split("|") if x.strip()}
    return set(base) | items if cell.startswith("+") else items


def build_specs(df: pd.DataFrame, reg: pd.DataFrame | None = None, syn: dict | None = None):
    """Returns (specs, registry rows that match no column)."""
    reg = load_registry() if reg is None else reg
    syn = load_synonyms() if syn is None else syn
    specs = {}
    for c in df.columns:
        r = reg.loc[c] if c in reg.index else None
        if r is not None:
            kind, flags = r["kind"], {x for x in r["flags"].split("+") if x}
        else:
            kind, flags = ("category" if df[c].dropna().nunique() <= 20 else "free_text"), set()
        lo, hi = KIND_BOUNDS.get(kind, (None, None))
        specs[c] = FieldSpec(
            name=c, kind=kind,
            sentinels=_sentinels(r["sentinels"] if r is not None else "", KIND_SENTINELS.get(kind, set())),
            placeholders={x for x in (r["placeholders"].split("|") if r is not None else []) if x},
            min_value=lo, max_value=hi,
            synonyms=dict(syn.get(c, {})),
            privacy_class=(r["privacy"] if r is not None and r["privacy"] else "standard"),
            classified=r is not None,
            description=r["description"] if r is not None else "",
            note=r["note"] if r is not None else "",

            owner=r["owner"] if r is not None else "",
            deferred="deferred" in flags, hide_values="hide_values" in flags,
            reject_year="reject_year" in flags, shift_signature="shift_signature" in flags,
            drop="drop_column" in flags,
        )
    return specs, [f for f in reg.index if f not in df.columns]

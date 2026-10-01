"""One place that goes raw -> clean -> checks -> flags, so no script can drift from another."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from .checks import analysis_flags, cross_field_checks
from .cleaning import clean_table, load_approved
from .config import CFG
from .registry import build_specs

PKG = Path(__file__).resolve().parent


def sha12(path) -> str | None:
    p = Path(path)
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12] if p.exists() else None


def code_sha() -> str:
    """Hash of everything that defines the rules: package code plus both registries."""
    h = hashlib.sha256()
    for p in [*sorted(PKG.glob("*.py")), CFG.registry_path, CFG.synonyms_path]:
        h.update(Path(p).read_bytes())
    return h.hexdigest()[:12]


def load_source(path=None) -> pd.DataFrame:
    return pd.read_csv(path or CFG.source_path, dtype=str, keep_default_na=False).replace({"": np.nan})


@dataclass
class Run:
    raw: pd.DataFrame
    specs: dict
    absent: list           # registry rows with no matching column in the data
    approved: dict
    clean: pd.DataFrame
    log: pd.DataFrame
    clusters: pd.DataFrame
    checks: dict
    flags: pd.DataFrame

    @classmethod
    def build(cls) -> "Run":
        raw = load_source()
        specs, absent = build_specs(raw)
        approved = load_approved()
        clean, log, clusters = clean_table(raw, specs, approved)
        checks = cross_field_checks(clean, log, specs)
        flags = analysis_flags(raw, clean, checks)
        if absent:
            print(f"NOTE: {len(absent)} registry row(s) match no column: {', '.join(absent)}")
        return cls(raw, specs, absent, approved, clean, log, clusters, checks, flags)

    @property
    def deferred(self) -> set:
        return {c for c, s in self.specs.items() if s.deferred}

    @property
    def record_id(self) -> pd.Series:
        r = self.raw
        return r["GMID"] if "GMID" in r else pd.Series(r.index, index=r.index)


def write_manifest(script: str, script_path=None, extra: dict | None = None) -> dict:
    """Run record: which inputs and settings produced the outputs next to it. Every script calls this."""
    settings = {k: v for k, v in asdict(CFG).items() if not k.endswith("_path") and k != "out_dir"}
    m = dict(
        script=script, generated=str(date.today()),
        source=None if CFG.share_safe else Path(CFG.source_path).name,  # no filenames in share-safe mode
        source_sha=sha12(CFG.source_path), approved_map_sha=sha12(CFG.approved_map_path),
        rules_sha=code_sha(), script_sha=sha12(script_path) if script_path else None,
        settings=settings, **(extra or {}),
    )
    CFG.out_dir.mkdir(exist_ok=True)
    (CFG.out_dir / f"manifest_{script}.json").write_text(json.dumps(m, indent=2, default=str))
    return m

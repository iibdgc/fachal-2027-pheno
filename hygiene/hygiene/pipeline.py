"""One place that goes raw -> clean -> overrides -> checks -> flags, so no script can drift."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

import pandas as pd

from .checks import analysis_flags, cross_field_checks
from .cleaning import clean_table, load_approved
from .config import CFG
from .htmlify import md_to_html
from .overrides import apply_overrides
from .registry import build_specs

PKG = Path(__file__).resolve().parent
OUT_KINDS = ("review", "internal", "machine")


def sha12(path) -> str | None:
    p = Path(path)
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12] if p.exists() else None


def code_sha() -> str:
    """Hash of everything that defines the rules: package code plus the rule CSVs."""
    h = hashlib.sha256()
    rule_paths = [*sorted(PKG.glob("*.py")), CFG.registry_path, CFG.synonyms_path]
    for p in rule_paths:
        h.update(Path(p).read_bytes())
    return h.hexdigest()[:12]


def load_source(path=None) -> pd.DataFrame:
    import numpy as np
    df = pd.read_csv(path or CFG.source_path, dtype=str, keep_default_na=False)
    return df.replace({"": np.nan})


def out(kind: str, name: str) -> Path:
    """Review = shareable sign-off packet; internal = has IDs or raw values; machine = tooling."""
    if kind not in OUT_KINDS:
        raise ValueError(f"unknown output kind: {kind}")
    d = CFG.out_dir / kind
    d.mkdir(parents=True, exist_ok=True)
    return d / name


def write_md(path, text, title=None) -> Path:
    """Writes the .md and a formatted .html next to it."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    p.with_suffix(".html").write_text(
        md_to_html(text, title or p.stem.replace("_", " ").title()), encoding="utf-8")
    return p


@dataclass
class Run:
    raw: pd.DataFrame
    specs: dict
    absent: list
    approved: dict
    clean: pd.DataFrame
    log: pd.DataFrame
    clusters: pd.DataFrame
    checks: dict
    flags: pd.DataFrame
    ov_log: pd.DataFrame = field(default_factory=pd.DataFrame)    # record_override changes
    ov_report: pd.DataFrame = field(default_factory=pd.DataFrame)  # per-override outcome

    @classmethod
    def build(cls) -> "Run":
        raw = load_source()
        # Map legacy identifier to new name for all downstream runs
        if "vcf_sample_id" in raw.columns:
            raw["well_barcode"] = raw["vcf_sample_id"]
            # Drop the legacy column so it does not appear in specs or later output
            raw = raw.drop(columns=["vcf_sample_id"])
        specs, absent = build_specs(raw)
        # ------------------------------------------------------------
        # Drop columns flagged with `drop_column` in the registry.
        # They are removed from the raw DataFrame and from the specs
        # mapping before any cleaning or downstream processing.
        drop_cols = [c for c, s in specs.items() if getattr(s, "drop", False)]
        if drop_cols:
            raw = raw.drop(columns=drop_cols)
            for c in drop_cols:
                specs.pop(c, None)
        # ------------------------------------------------------------
        approved = load_approved()
        clean, log, clusters = clean_table(raw, specs, approved)
        clean, ov_log, ov_report = apply_overrides(raw, clean)
        if not ov_log.empty:
            log = pd.concat([log, ov_log], ignore_index=True) if not log.empty else ov_log
        checks = cross_field_checks(clean, log, specs)
        flags = analysis_flags(raw, clean, checks)
        if absent:
            print(f"NOTE: {len(absent)} registry row(s) match no column: {', '.join(absent)}")
        return cls(raw, specs, absent, approved, clean, log, clusters, checks, flags,
                   ov_log, ov_report)

    @property
    def deferred(self) -> set:
        return {c for c, s in self.specs.items() if s.deferred}

    @property
    def record_id(self) -> pd.Series:
        r = self.raw
        if "GMID" in r:
            g = r["GMID"].astype("object")
            return g.where(g.notna(), "line" + (r.index + 2).astype(str))
        return "line" + (r.index + 2).astype(str)


def write_manifest(script: str, script_path=None, extra: dict | None = None) -> dict:
    """Run record: which inputs, rules and corrections produced the outputs."""
    settings = {k: v for k, v in asdict(CFG).items() if not k.endswith("_path") and k != "out_dir"}
    m = dict(
        script=script, generated=str(date.today()),
        source=None if CFG.share_safe else Path(CFG.source_path).name,
        source_sha=sha12(CFG.source_path),
        overrides_sha=sha12(CFG.overrides_path), decision_log_sha=sha12(CFG.decision_log_path),
        rules_sha=code_sha(), script_sha=sha12(script_path) if script_path else None,
        settings=settings, **(extra or {}),
    )
    p = out("machine", f"manifest_{script}.json")
    p.write_text(json.dumps(m, indent=2, default=str))
    return m

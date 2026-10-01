"""Analyst-editable settings. Anything that changes a result lives here or in rules/."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    # input data
    source_path: str = "current_curated_master_table_enriched_dedup_flagged.csv"
    out_dir: Path = Path("hygiene_out")

    # rules (all human-decided inputs live in rules/)
    registry_path: Path = ROOT / "rules" / "field_registry.csv"
    synonyms_path: Path = ROOT / "rules" / "value_synonyms.csv"
    approved_map_path: Path = ROOT / "rules" / "value_maps_approved.csv"
    decision_log_path: Path = ROOT / "rules" / "decision_log.csv"
    overrides_path: Path = ROOT / "rules" / "record_overrides.csv"

    # reporting
    share_safe: bool = True      # counts < k_share shown as "<5"; names and IDs never printed
    k_share: int = 5

    # plausible ranges
    current_year: int = date.today().year
    year_lo: int = 1900
    age_max: int = 110
    count_max: int = 200
    serial_lo: int = 20000       # Excel date serials ~1954-2064
    serial_hi: int = 60000

    # policies
    unknown_policy: str = "null"           # "null": Unknown-like labels -> empty; "level": keep 'Unknown'
    two_digit_yob_to_19xx: bool = False    # decide with 05_diagnostics section 3 + the cohort owner
    diag_age_tol: int = 1                  # years of slack in diag_age vs diag_yr - yob
    control_means_control: str = "1"       # value of `control` that denotes a control
    shift_min_hits: int = 3                # quarantined shift-signature fields in a row => suspected shift
    exclude_no_gmid: bool = False          # decision 1a (2026-10-01): rows without a GMID stay in the set

    def __post_init__(self):
        assert self.unknown_policy in ("null", "level"), "unknown_policy must be 'null' or 'level'"
        assert self.control_means_control in ("0", "1"), "control_means_control must be '0' or '1'"

    @property
    def case_code(self) -> str:
        return "0" if self.control_means_control == "1" else "1"


CFG = Settings()

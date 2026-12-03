"""Analyst-editable settings. Anything that changes a result lives here or in rules/."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Settings:
    # input data
    source_path: str = "current_curated_master_table_enriched_dedup_flagged.csv"
    out_dir: Path = Path("hygiene_out")

    # rules (all human-decided inputs live in rules/)
    registry_path: Path = ROOT / "rules" / "field_registry.csv"
    synonyms_path: Path = ROOT / "rules" / "value_synonyms.csv"

    decision_log_path: Path = ROOT / "rules" / "decision_log.csv"
    overrides_path: Path = ROOT / "rules" / "record_overrides.csv"

    # reporting
    share_safe: bool = True      # counts < k_share shown as "<5"; names and IDs never printed
    k_share: int = 5
    # New configurable thresholds for technical‑debt refactor
    max_vocab_levels: int = 50  # max levels shown before truncating in data dictionary
    heavy_unknown_threshold: int = 5  # number of unknown-like binary fields to flag as "heavy"
    two_digit_yob_min: int = 20  # lower bound for treating two‑digit YOB as 19xx window
    issue_group_min: int = 25  # minimum number of rows for issue‑by‑source reporting
    suspect_quarantine_min: int = 3  # rows with >= this many quarantined fields are reported
    fill_rate_diff_pct: int = 20  # percent difference cut‑off for fill‑rate comparison
    concentration_pct: float = 0.5  # top‑source concentration threshold
    shift_partial_min: int = 1  # lower bound for partial shift detection
    two_digit_yob_expand_confidence: float = 0.90  # confidence percent for auto‑expanding two‑digit YOB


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
        # Load overrides from the magic‑number thresholds CSV if present.
        # This allows users to adjust thresholds without editing code.
        import csv
        from pathlib import Path
        csv_path = Path(__file__).parents[1] / "rules" / "magic_number_thresholds.csv"
        if csv_path.is_file():
            with csv_path.open(newline="") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    key = row.get("parameter")
                    if not key:
                        continue
                    # Convert to appropriate type based on the default attribute type
                    if hasattr(self, key):
                        cur_val = getattr(self, key)
                        # Try int, then float, else keep string
                        try:
                            new_val = int(row.get("default", cur_val))
                        except ValueError:
                            try:
                                new_val = float(row.get("default", cur_val))
                            except ValueError:
                                new_val = row.get("default", cur_val)
                        setattr(self, key, new_val)
        # existing behavior (if any) continues below
        assert self.unknown_policy in ("null", "level"), "unknown_policy must be 'null' or 'level'"
        assert self.control_means_control in ("0", "1"), "control_means_control must be '0' or '1'"

    @property
    def case_code(self) -> str:
        return "0" if self.control_means_control == "1" else "1"


CFG = Settings()

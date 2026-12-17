import glob
import os
import re
import warnings
from pathlib import Path

import pandas as pd

# ── Configuration ──────────────────────────────────────────────────────────────
INPUT_DIR = "./input_csvs"
OUTPUT_DIR = "./sanitized_csvs"
REDACTED = "[REDACTED]"

# Column name substrings/patterns whose VALUES should never be redacted.
# These are de-identified sample/participant IDs that must be preserved.
ID_COLUMN_KEYWORDS = [
    "sample_id",
    "consortium_id",
    "record_id",
    "redcap_survey_identifier",
    "family_id",
    "local_pedigree",
    "pedigree",
    "individual",
    "individual_id",
    "local_id",
    "dna_id",
    "dna_blood_id",
    "dna_saliva_id",
    "blood_dna_id",
    "saliva_dna_id",
    "oragene_barcode",
    "fisher_dna_id",
    "rutgers_id",
    "diet_id",
    "center_sample_id",
    "orig_sample_id",
    "immunochip",
    "grid",  # Phase3lock GRID column
    "iid",  # PLINK-style individual ID
    "fid",  # PLINK-style family ID
    "pbmc1_id",
    "pbmc2_id",
    "tib_rna_id",
    "tib_dna_id",
    "cb_rna_id",
    "cb_dna_id",
    "rsb_rna_id",
    "rsb_dna_id",
    "cecum_rna_id",
    "cecum_dna_id",
    "cecum_hist_id",
    "rectum_rna_id",
    "rectum_dna_id",
    "rectum_hist_id",
    "colon_rna_id",
    "colon_dna_id",
    "colon_hist_id",
    "sc_cid",
    "sc_aid",
    "stool_cid",
    "stool_aid",
    "cid_father",
    "cid_mother",
    "cid_child",
    "_id",  # catch-all suffix: any column ending in _id
    "voucher_number",
    "other_id",
]

# ── Regex Patterns for PHI Detection ──────────────────────────────────────────
PATTERNS = {
    "ssn": r"\b\d{3}[-\s]?\d{2}[-\s]?\d{4}\b",
    "phone": r"\b(\+1[-.\s]?)?(\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4})\b",
    "email": r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b",
    "ip_address": r"\b(?:\d{1,3}\.){3}\d{1,3}\b",
    "url": r"https?://[^\s,]+|www\.[^\s,]+",
    "zip_code": r"\b\d{5}(?:-\d{4})?\b",
    "vin": r"\b[A-HJ-NPR-Z0-9]{17}\b",
    "mrn": r"\b(MRN|MR#?|Medical Record)[:\s#]*\d+\b",
    "npi": r"\bNPI[:\s#]*\d{10}\b",
    "dea": r"\b[A-Z]{2}\d{7}\b",
    "account_num": r"\b(Acct|Account)[:\s#]*[\w\-]+\b",
    "license_num": r"\b(Lic|License)[:\s#]*[\w\-]+\b",
    "device_serial": r"\b(SN|Serial)[:\s#]*[\w\-]+\b",
    # Ages over 89 must also be redacted per Safe Harbor
    "age_over_89": r"\b(1[0-9]{2}|9[0-9])\s*(years?\s*old|yo|y\.?o\.?)\b",
}

# Date formats to convert to year-only
DATE_PATTERNS = [
    # ISO: 2024-03-15, 2024/03/15
    (r"\b(\d{4})[-/](0?[1-9]|1[0-2])[-/](0?[1-9]|[12]\d|3[01])\b", 1),
    # US: 03/15/2024, 3-15-2024, March 15, 2024
    (r"\b(0?[1-9]|1[0-2])[-/](0?[1-9]|[12]\d|3[01])[-/](\d{4})\b", 3),
    # Written: March 15, 2024 / 15 March 2024
    (
        r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
        r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|"
        r"Dec(?:ember)?)\s+\d{1,2},?\s+(\d{4})\b",
        None,
        "written_mdy",
    ),
    (
        r"\b\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|"
        r"Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|"
        r"Nov(?:ember)?|Dec(?:ember)?)\s+(\d{4})\b",
        None,
        "written_dmy",
    ),
    # Month/Year only: 03/2024, March 2024
    (r"\b(0?[1-9]|1[0-2])/(\d{4})\b", 2),
    (
        r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
        r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|"
        r"Dec(?:ember)?)\s+(\d{4})\b",
        None,
        "written_my",
    ),
]


def is_id_column(col_name: str) -> bool:
    """Return True if the column name matches any known ID keyword."""
    col_lower = col_name.lower()
    for kw in ID_COLUMN_KEYWORDS:
        # Support suffix matching (e.g. "_id") and substring matching
        if kw.startswith("_"):
            if col_lower.endswith(kw):
                return True
        else:
            if kw in col_lower:
                return True
    return False


def extract_year_from_date(value: str) -> str:
    """Attempt to parse a date string and return only the year."""
    try:
        parsed = pd.to_datetime(value, errors="raise")
        return str(parsed.year)
    except Exception:
        pass

    for entry in DATE_PATTERNS:
        pattern = entry[0]
        year_group = entry[1]
        label = entry[2] if len(entry) > 2 else None

        match = re.search(pattern, value, re.IGNORECASE)
        if match:
            if label in ("written_mdy", "written_dmy", "written_my"):
                return match.group(1)
            elif year_group:
                return match.group(year_group)

    return value


def is_date_column(series: pd.Series, col_name: str) -> bool:
    """Heuristic: detect if a column likely contains dates."""
    date_keywords = [
        "date",
        "dob",
        "birth",
        "admit",
        "discharge",
        "visit",
        "created",
        "updated",
        "timestamp",
        "time",
        "dt_",
    ]
    if any(kw in col_name.lower() for kw in date_keywords):
        return True

    sample = series.dropna().astype(str).head(20)
    if len(sample) == 0:
        return False

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        try:
            parsed_count = (
                pd.to_datetime(sample, errors="coerce", format="mixed").notna().sum()
            )
        except TypeError:
            parsed_count = (
                pd.to_datetime(sample, errors="coerce", infer_datetime_format=True)
                .notna()
                .sum()
            )

    return parsed_count / len(sample) >= 0.7


def redact_phi_in_string(value: str) -> str:
    """Apply all PHI regex patterns to a string value."""
    if not isinstance(value, str):
        return value
    for label, pattern in PATTERNS.items():
        value = re.sub(pattern, REDACTED, value, flags=re.IGNORECASE)
    return value


def sanitize_dataframe(df: pd.DataFrame) -> tuple[pd.DataFrame, list]:
    """
    Sanitize a DataFrame:
    - Skip PHI redaction entirely for known de-identified ID columns
    - Convert date columns to year-only
    - Redact PHI patterns in all other string columns
    Returns sanitized DataFrame and a list of flagged column names.
    """
    flagged_columns = []
    df = df.copy()

    for col in df.columns:
        col_lower = col.lower()

        # Flag columns that may contain biometric or sensitive identifiers
        biometric_keywords = [
            "fingerprint",
            "retina",
            "iris",
            "voiceprint",
            "biometric",
            "face",
            "photo",
            "image",
            "name",
            "ssn",
            "social_security",
            "mrn",
            "npi",
        ]
        if any(kw in col_lower for kw in biometric_keywords):
            flagged_columns.append(col)

        # Never redact known de-identified ID columns
        if is_id_column(col):
            continue

        # Date columns: convert to year only
        if is_date_column(df[col], col):
            df[col] = df[col].apply(
                lambda v: extract_year_from_date(str(v)) if pd.notna(v) else v
            )
        else:
            # Apply PHI regex redaction to string-type columns
            if df[col].dtype == object:
                df[col] = df[col].apply(redact_phi_in_string)

    return df, flagged_columns


def sanitize_csv_files(input_dir: str, output_dir: str):
    """Process all CSV files in input_dir and write sanitized versions to output_dir."""
    os.makedirs(output_dir, exist_ok=True)
    csv_files = glob.glob(os.path.join(input_dir, "**/*.csv"), recursive=True)

    if not csv_files:
        print(f"No CSV files found in {input_dir}")
        return

    for filepath in csv_files:
        print(f"\nProcessing: {filepath}")
        try:
            df = pd.read_csv(filepath, dtype=str, low_memory=False)
            sanitized_df, flagged = sanitize_dataframe(df)

            rel_path = os.path.relpath(filepath, input_dir)
            out_path = os.path.join(output_dir, rel_path)
            os.makedirs(os.path.dirname(out_path), exist_ok=True)

            sanitized_df.to_csv(out_path, index=False)
            print(f"  ✓ Saved to: {out_path}")

            if flagged:
                print(f"  ⚠ Manually review these columns for PHI: {flagged}")

        except Exception as e:
            print(f"  ✗ Error processing {filepath}: {e}")


# ── Entry Point ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    sanitize_csv_files(INPUT_DIR, OUTPUT_DIR)

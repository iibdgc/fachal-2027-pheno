import pandas as pd
from hygiene.cleaning import clean_table
from hygiene.registry import FieldSpec, load_registry, build_specs


def test_case_control_definition():
    df = pd.DataFrame({
        "diag": ["CD", pd.NA],
        "surgery": [0, 0],
        "dis_behavior": [0, 0],
        "dis_loc_ileal": [0, 0],
        "dis_loc_colorectal": [0, 0],
        "dis_loc_proctitis": [0, 0],
        "dis_loc_left": [0, 0],
        "dis_loc_extensive": [0, 0],
        "affection": ["Unaffected", "Unaffected"],
        "control": [1, 1],
    })
    from hygiene.registry import build_specs
    specs, _ = build_specs(df)
    cleaned, log, _ = clean_table(df, specs)
    # Row 0 should become Affected and control 0
    assert cleaned.at[0, "affection"] == "Affected"
    assert cleaned.at[0, "control"] == 0
    # Log should contain entries for affection and control changes
    assert any(log["field"] == "affection"), "affection change not logged"
    assert any(log["field"] == "control"), "control change not logged"


def test_diag_age_derivation():
    df = pd.DataFrame({
        "diag_age": [pd.NA, 10],
        "diag_yr": [2000, 1995],
        "yob": [1980, 1985],
    })
    specs, _ = build_specs(df)
    cleaned, log, _ = clean_table(df, specs)
    # Derived age should be 20 for first row
    assert cleaned.at[0, "diag_age"] == 20
    assert any(log["field"] == "diag_age"), "diag_age change not logged"


def test_surgery_flag_fix():
    df = pd.DataFrame({
        "surgery": [0, 1],
        "surgery_acute": [1, 0],
        "surgery_dysplasia": [0, 0],
        "surgery_chronic": [0, 0],
    })
    specs, _ = build_specs(df)
    cleaned, log, _ = clean_table(df, specs)
    assert cleaned.at[0, "surgery"] == 1
    assert any(log["field"] == "surgery"), "surgery change not logged"


def test_two_digit_yob_expansion():
    df = pd.DataFrame({"yob": ["85", "1990", pd.NA]})
    specs, _ = build_specs(df)
    cleaned, log, _ = clean_table(df, specs)
    assert cleaned.at[0, "yob"] == "1985"
    assert any(log["field"] == "yob"), "yob expansion not logged"

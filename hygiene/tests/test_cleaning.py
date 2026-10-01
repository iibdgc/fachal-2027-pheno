import numpy as np
import pandas as pd
from hygiene.cleaning import clean_table, make_resolver
from hygiene.registry import KINDS, FieldSpec, load_registry
from hygiene.util import fmt_n


def res(kind, value, series=None, **kw):
    sp = FieldSpec("x", kind, **kw)
    return make_resolver(sp, pd.Series(series or [value]), {})[0](value)


def test_registry_is_valid():
    reg = load_registry()
    assert set(reg.kind) <= KINDS and reg.index.is_unique


def test_binary():
    assert res("binary", "Yes")[0] == "1"
    assert res("binary", "maybe")[2] == "quarantine"


def test_year():
    assert res("year", "1986.0")[:2] == ("1986", "float_formatted_int")
    assert res("year", "44000")[0] == "2020"  # Excel serial
    assert res("year", "1850")[2] == "quarantine"


def test_age_with_year_and_sentinel():
    assert res("age", "1990", min_value=0, max_value=110)[1] == "year_in_non_year_field"
    assert (
        res("count", "999", sentinels={"999"}, min_value=0, max_value=200)[1]
        == "sentinel_code"
    )


def test_category_merge():
    assert res("category", "male", series=["Male", "Male", "male"])[0] == "Male"


def test_idempotent():
    df = pd.DataFrame(
        {"sex": ["Male", "male", np.nan], "yob": ["1980.0", "44000", "1850"]}
    )
    specs = {"sex": FieldSpec("sex", "category"), "yob": FieldSpec("yob", "year")}
    clean, _, _ = clean_table(df, specs)
    _, log2, _ = clean_table(clean, specs)
    assert log2[log2.action != "flag"].empty


def test_share_safe_mask():
    assert fmt_n(3) == "<5" and fmt_n(0) == "0" and fmt_n(5) == "5"

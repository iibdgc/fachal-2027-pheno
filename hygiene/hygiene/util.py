from __future__ import annotations

import re
import unicodedata

import pandas as pd

from .config import CFG

INT_RE = re.compile(r"^-?\d+(\.0+)?$")


def fix_mojibake(s: str) -> str:
    if "Ã" in s or "Â" in s:
        try:
            return s.encode("cp1252").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return s
    return s


def ws_clean(x) -> str:
    s = unicodedata.normalize("NFKC", fix_mojibake(str(x))).replace("\u00a0", " ")
    return re.sub(r"\s+", " ", s).strip()


def norm_key(v) -> str:
    """lowercase, no apostrophes, hyphen/underscore -> space, no spaces around '/', trailing '.' removed."""
    s = ws_clean(v).lower().replace("'", "").replace("’", "").replace("_", " ")
    s = re.sub(
        r"(?<=[a-z])-(?=[a-z])", " ", s
    )  # hyphen between letters only (keeps -9)
    s = re.sub(r"\s*/\s*", "/", s)
    s = re.sub(r"\s+", " ", s).strip().rstrip(".").strip()
    return re.sub(r"\.0+$", "", s) if INT_RE.match(s) else s  # '0.0' == '0'


def is_compound(v: str) -> bool:
    return bool(
        re.search(r"[;|,]", re.sub(r"\([^)]*\)", "", v))
    )  # ignore '/' and text in ()


def fmt_n(n, thousands: bool = False) -> str:
    """Count; below k_share it is masked in share-safe mode."""
    n = int(n)
    if CFG.share_safe and 0 < n < CFG.k_share:
        return f"<{CFG.k_share}"
    return f"{n:,}" if thousands else str(n)


def highlight_todos(text: str) -> str:
    """Wrap occurrences of TODO in a colored span for markdown/html rendering."""
    span = '<span style="color:#d9534f;font-weight:bold;">TODO</span>'
    return re.sub(r'\bTODO\b', span, text)
    """Count; below k_share it is masked in share-safe mode."""
    n = int(n)
    if CFG.share_safe and 0 < n < CFG.k_share:
        return f"<{CFG.k_share}"
    return f"{n:,}" if thousands else str(n)


def md_table(df: pd.DataFrame) -> str:
    if df.empty:
        return "_none_\n"
    cols = list(df.columns)
    out = [
        "| " + " | ".join(map(str, cols)) + " |",
        "|" + "|".join("---" for _ in cols) + "|",
    ]
    for _, r in df.iterrows():
        out.append(
            "| "
            + " | ".join(str(x).replace("|", "\\|").replace("\n", " ") for x in r)
            + " |"
        )
    return "\n".join(out) + "\n"

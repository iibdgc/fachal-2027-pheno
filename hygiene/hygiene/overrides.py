"""Record-level overrides: rules/record_overrides.csv, one row per corrected cell.

record = GMID, or 'line<N>' (source CSV line number, header = line 1) when there is no GMID.
value  = the final value the field should hold; blank = empty the cell.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .config import CFG

REPCOLS = [
    "row",
    "source_line",
    "record",
    "field",
    "old",
    "new",
    "status",
    "note",
    "reviewer",
    "date",
]
LOGCOLS = ["row", "field", "old", "new", "rule", "action"]


def apply_overrides(raw: pd.DataFrame, clean: pd.DataFrame):
    p = CFG.overrides_path
    if not p.exists():
        return clean, pd.DataFrame(columns=LOGCOLS), pd.DataFrame(columns=REPCOLS)

    ovr = pd.read_csv(p, dtype=str, keep_default_na=False)
    missing = {"record", "field", "value", "note", "reviewer", "date"} - set(
        ovr.columns
    )
    if missing:
        raise ValueError(f"record_overrides.csv is missing columns: {sorted(missing)}")
    ovr = ovr[["record", "field", "value", "note", "reviewer", "date"]]
    ovr = ovr[(ovr.record.str.strip() != "") | (ovr.field.str.strip() != "")]

    gmaps: dict = {}
    if "GMID" in raw:
        for ix, g in raw["GMID"].items():
            if isinstance(g, str) and g.strip():
                gmaps.setdefault(g.strip(), []).append(ix)

    logs, rows = [], []
    for r in ovr.itertuples(index=False):
        record, fld = (r.record.strip(), r.field.strip())
        new_v, status = r.value.strip(), ""
        idx = None
        if not record:
            status = "invalid_record"
        elif record.lower().startswith("line"):
            try:
                idx = int(record[4:]) - 2
            except ValueError:
                status = "invalid_record"
            if status == "" and idx not in raw.index:
                status = "not_found"
        else:
            idxs = gmaps.get(record, [])
            if not idxs:
                status = "not_found"
            elif len(idxs) > 1:
                status = "ambiguous"
            else:
                idx = idxs[0]
        if status:
            rows.append(
                dict(
                    row="",
                    source_line="",
                    record=record,
                    field=fld,
                    old="",
                    new=f"'{new_v}'" if new_v else "(blank)",
                    status=status,
                    note=r.note,
                    reviewer=r.reviewer,
                    date=r.date,
                )
            )
            continue
        if fld not in clean.columns:
            rows.append(
                dict(
                    row=idx,
                    source_line=idx + 2,
                    record=record,
                    field=fld,
                    old="",
                    new="(blank)",
                    status="unknown_field",
                    note=r.note,
                    reviewer=r.reviewer,
                    date=r.date,
                )
            )
            continue
        old_v = clean.at[idx, fld]
        old_s = None if pd.isna(old_v) else str(old_v)
        if new_v:
            if old_s == new_v:
                status = "no_change"
            else:
                clean.at[idx, fld] = new_v
                status = "applied"
                logs.append(
                    dict(
                        row=idx,
                        field=fld,
                        old=old_s,
                        new=new_v,
                        rule="record_override",
                        action="convert",
                    )
                )
        else:
            if old_s is None:
                status = "no_change"
            else:
                clean.at[idx, fld] = np.nan
                status = "applied"
                logs.append(
                    dict(
                        row=idx,
                        field=fld,
                        old=old_s,
                        new=None,
                        rule="record_override",
                        action="null",
                    )
                )
        rows.append(
            dict(
                row=idx,
                source_line=idx + 2,
                record=record,
                field=fld,
                old=old_s if old_s is not None else "(blank)",
                new=new_v if new_v else "(blank)",
                status=status,
                note=r.note,
                reviewer=r.reviewer,
                date=r.date,
            )
        )

    log_df = pd.DataFrame(logs, columns=LOGCOLS)
    rep = pd.DataFrame(rows, columns=REPCOLS)
    if len(rep):
        n_applied = int((rep.status == "applied").sum())
        n_err = int(
            rep.status.isin(
                ["not_found", "ambiguous", "unknown_field", "invalid_record"]
            ).sum()
        )
        print(
            f"Record overrides: {len(rep)} row(s) - applied {n_applied}, "
            f"no_change {int((rep.status == 'no_change').sum())}, errors {n_err} "
            f"(full report: internal/overrides_applied.csv)"
        )
    return clean, log_df, rep

"""06_review_packet.py - builds the review packet: shareable review/ docs, record-level worksheets
and the records_to_review navigation file, plus machine/open_items.csv (feeds the release gate)."""

import json
import sys
from datetime import date

from hygiene.config import CFG
from hygiene.htmlify import bundle_html
from hygiene.pipeline import Run, out, sha12, write_manifest, write_md
from hygiene.review import (
    open_items,
    open_questions_md,
    records_html,
    records_to_review,
    rulebook_md,
    # signoff_md,
    what_changed_md,
    worksheets,
)

run = Run.build()



m1p = CFG.out_dir / "machine" / "manifest_01_hygiene_report.json"
m1 = json.loads(m1p.read_text(encoding="utf-8")) if m1p.exists() else {}
if not m1p.exists():
    sys.exit("packet: 01 manifest missing - can't verify hygiene_report.md "
             "freshness; re-run: python run_all.py --discover")
if m1.get("source_sha") != sha12(CFG.source_path):
    sys.exit("packet: machine/hygiene_report.md is from an earlier run "
             "(source hash mismatch); re-run: python run_all.py --discover")


# review/ - share-safe, no IDs, no raw values (each .md gets a formatted .html)
write_md(out("review", "rulebook.md"), rulebook_md(run))
# exec_path = out("review", "executive_summary.md")
# write_md(exec_path, exec_path.read_text(encoding="utf-8"))
write_md(out("review", "open_questions.md"), open_questions_md(run))
# signoff omitted (no content)

# review/review_worksheets/ - record-level, has IDs (one file per review topic)
ws = worksheets(run)
wsdir = CFG.out_dir / "review" / "review_worksheets"
wsdir.mkdir(parents=True, exist_ok=True)
for name, w in ws.items():
    w.to_csv(wsdir / f"{name}.csv", index=False)

# review/records_to_review - the untouched SOT table + filter columns (your navigation file)
rt = records_to_review(run)
rt.to_csv(out("review", "records_to_review.csv"), index=False)
out("review", "records_to_review.html").write_text(records_html(rt), encoding="utf-8")

# machine/open_items.csv - the current slate of items; the release gate checks it vs decision_log
items = open_items(run)
items.to_csv(out("machine", "open_items.csv"), index=False)

write_manifest("06_review_packet", __file__,
               extra=dict(worksheets={k: len(v) for k, v in ws.items()},
                          open_items=list(items["id"])))
print(f"Wrote review/ (4 docs + HTML), {len(ws)} worksheets in review/review_worksheets/, "
      "review/records_to_review.{csv,html}, machine/open_items.csv")
for name, w in ws.items():
    print(f"  worksheet {name}: {len(w)} row(s)")
    
# one self-contained review file (the single entry point for reviewers)
docs = [
    ("open_questions", "Decisions to review",          "review", "open_questions.md"),
    ("rulebook",       "Rulebook",                     "review", "rulebook.md"),
    # ("executive_summary", "Executive summary",           "review", "executive_summary.md"),
    ("hygiene_report", "Hygiene Report (technical)",   "review", "hygiene_report.md"),
    ("dictionary",     "Data dictionary",              "review", "data_dictionary.md"),
    # ("signoff",        "Sign-off",                     "review", "signoff.md"),
    # ("hygiene_report", "Hygiene report (technical)",   "machine", "hygiene_report.md"),
]
missing = [f"{k}/{n}" for _i, _l, k, n in docs if not (CFG.out_dir / k / n).exists()]
if missing:
    sys.exit(f"packet: missing {missing} - run the full pipeline (python run_all.py) first")
parts = [(i, label, (CFG.out_dir / k / n).read_text(encoding="utf-8")) for i, label, k, n in docs]
out("review", "packet.html").write_text(
    bundle_html(parts, f"Review packet - {date.today()}"), encoding="utf-8")
print("Wrote review/packet.html (single-file, tabbed)")

"""06_review_packet.py - builds the review packet: shareable review/ docs, record-level worksheets
and the records_to_review navigation file, plus machine/open_items.csv (feeds the release gate)."""
from hygiene.config import CFG
from hygiene.pipeline import Run, out, write_manifest, write_md
from hygiene.review import (
    open_items,
    open_questions_md,
    records_html,
    records_to_review,
    rulebook_md,
    signoff_md,
    what_changed_md,
    worksheets,
)

run = Run.build()

# review/ - share-safe, no IDs, no raw values (each .md gets a formatted .html)
write_md(out("review", "rulebook.md"), rulebook_md(run))
write_md(out("review", "what_changed.md"), what_changed_md(run))
write_md(out("review", "open_questions.md"), open_questions_md(run))
write_md(out("review", "signoff.md"), signoff_md(run))

# internal/review_worksheets/ - record-level, has IDs (one file per review topic)
ws = worksheets(run)
wsdir = CFG.out_dir / "internal" / "review_worksheets"
wsdir.mkdir(parents=True, exist_ok=True)
for name, w in ws.items():
    w.to_csv(wsdir / f"{name}.csv", index=False)

# internal/records_to_review - the untouched SOT table + filter columns (your navigation file)
rt = records_to_review(run)
rt.to_csv(out("internal", "records_to_review.csv"), index=False)
out("internal", "records_to_review.html").write_text(records_html(rt), encoding="utf-8")

# machine/open_items.csv - the current slate of items; the release gate checks it vs decision_log
items = open_items(run)
items.to_csv(out("machine", "open_items.csv"), index=False)

write_manifest("06_review_packet", __file__,
               extra=dict(worksheets={k: len(v) for k, v in ws.items()},
                          open_items=list(items["id"])))
print(f"Wrote review/ (4 docs + HTML), {len(ws)} worksheets in internal/review_worksheets/, "
      "internal/records_to_review.{csv,html}, machine/open_items.csv")
for name, w in ws.items():
    print(f"  worksheet {name}: {len(w)} row(s)")

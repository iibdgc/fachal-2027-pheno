"""python run_all.py              -> 02, 03, 04, 06   (production: rules unchanged)
python run_all.py --discover      -> 01, 05 first (after new data or a rule change)
python run_all.py --release       -> build everything, then package to hygiene_out/release/
                                      if every open item is decided/deferred in rules/decision_log.csv"""

import argparse
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pandas as pd
from hygiene.config import CFG
from hygiene.pipeline import code_sha, sha12

HERE = Path(__file__).resolve().parent
DISCOVER = ["01_hygiene_report.py", "05_diagnostics.py"]
PRODUCE = ["02_apply_cleaning.py", "03_build_data_dictionary.py",
           "04_analyst_briefing.py", "06_review_packet.py"]

ap = argparse.ArgumentParser()
ap.add_argument("--discover", action="store_true", help="also run 01 and 05 (before 02-04)")
ap.add_argument("--skip-review", action="store_true", help="skip building the review packet (06_review_packet.py) if it already exists")
ap.add_argument("--release", action="store_true",
                help="build everything, then release if all decisions are resolved")
args = ap.parse_args()
# Build list of scripts to run
scripts_to_run = []
if args.discover:
    scripts_to_run.extend(DISCOVER)
# Core production steps (cleaning, dictionary, briefing)
scripts_to_run.extend([s for s in PRODUCE if s != "06_review_packet.py"])
# Conditionally add the review packet step
if not args.skip_review:
    scripts_to_run.append("06_review_packet.py")
else:
    # If the packet does not exist, still run it to generate it
    packet_path = CFG.out_dir / "review" / "packet.html"
    if not packet_path.is_file():
        scripts_to_run.append("06_review_packet.py")
for s in scripts_to_run:
    print(f"\n=== {s} ===", flush=True)
    subprocess.run([sys.executable, str(HERE / s)], check=True, cwd=HERE)

# After the main pipeline steps, reorganise the output structure
print("\n=== repackage_outputs.py ===", flush=True)
subprocess.run([sys.executable, str(HERE / "hygiene" / "repackage_outputs.py")], check=True, cwd=HERE)

def do_release():
    from hygiene.review import decision_log_df
    items_p = CFG.out_dir / "logs" / "open_items.csv"
    if not items_p.exists():
        sys.exit("No open_items.csv yet - the production run above should have created it.")
    log = decision_log_df()
    unresolved = [str(i) for i in pd.read_csv(items_p, dtype=str)["id"]
                  if (log.loc[i, "status"] if i in log.index else "open") not in ("decided", "deferred")]
    if unresolved:
        sys.exit(f"RELEASE BLOCKED: {len(unresolved)} unresolved item(s): {', '.join(unresolved)}.\n"
                 "Answer them in rules/decision_log.csv (status: decided, or deferred with a note), "
                 "then re-run: python run_all.py --release")
    rel = CFG.out_dir / "release"
    if rel.exists():
        shutil.rmtree(rel)
    rel.mkdir(parents=True)
    keep = ["packet.html", "rulebook.md", "what_changed.md", "open_questions.md",
            "signoff.md", "analyst_briefing.md", "data_dictionary.md", "diagnostics.md",
            "data_dictionary.md", "diagnostics.md",
            "master_pheno_table.csv", "analysis_flags.csv",
            "data_dictionary.csv", "data_dictionary.json", "cleaning_summary.json"]
    n = 0
    for kind in ("review", "internal", "logs"):
        for name in keep:
            src = CFG.out_dir / kind / name
            if src.exists():
                shutil.copy2(src, rel / name)
                n += 1
    (rel / "RELEASE.txt").write_text(
        f"Release: {date.today()}\n"
        f"source_sha={sha12(CFG.source_path)}  rules_sha={code_sha()}  "
        f"overrides_sha={sha12(CFG.overrides_path)}  decision_log_sha={sha12(CFG.decision_log_path)}\n")
    print(f"Released {n} file(s) to {rel}/ (hash snapshot in RELEASE.txt)")

if args.release:
    do_release()

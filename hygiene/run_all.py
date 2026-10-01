"""python run_all.py              -> 02, 03, 04   (production: rules unchanged)
python run_all.py --discover   -> 01, 05 first (after new data or a rule change)"""

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DISCOVER = ["01_hygiene_report.py", "05_diagnostics.py"]
PRODUCE = [
    "02_apply_cleaning.py",
    "03_build_data_dictionary.py",
    "04_analyst_briefing.py",
]

ap = argparse.ArgumentParser()
ap.add_argument(
    "--discover", action="store_true", help="also run 01 and 05 (before 02-04)"
)
args = ap.parse_args()
for s in (DISCOVER if args.discover else []) + PRODUCE:
    print(f"\n=== {s} ===", flush=True)
    subprocess.run(
        [sys.executable, str(HERE / s)], check=True, cwd=HERE
    )  # stops on the first failure, including 02's idempotency assert

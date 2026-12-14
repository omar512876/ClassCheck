"""Backfill run v1 for submissions analyzed before run versioning existed.

Usage:
    python scripts/backfill_analysis_runs.py

Idempotent: submissions that already have a run are skipped. After the runs
are created, all derived report rollups are rebuilt from raw runs.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

import analysis_runs
import rollups


def main():
    created = analysis_runs.backfill_legacy_runs()
    print(f"Backfilled {created} analysis run(s).")
    counts = rollups.rebuild_all()
    print(
        "Rebuilt rollups: "
        f"{counts['class']} class, {counts['assignment']} assignment, {counts['student']} student."
    )


if __name__ == "__main__":
    main()

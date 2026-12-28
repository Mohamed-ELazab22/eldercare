"""Import the DDInter downloadable dataset (8 ATC-group files) from a local folder
(M5 decision 5, ADR-029). The files are never committed; see the README for where to
download them.

Run from backend/ with the virtual environment active:

    python -m app.import_ddinter --dir D:/ElderCare-Data/ddinter-check
    python -m app.import_ddinter --dir <folder> --retrieved 2026-12-18

Then import the brand list: python -m app.import_catalog. Re-running replaces the DDInter
pairs read from these files; pairs read from DDInter's drug pages are newer and are kept
(ADR-035). Stored safety checks keep their own copy of what they showed (BR-012).
"""

import argparse
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from app.core.database import get_session_factory
from app.modules.safety.importing import DataImportError, import_ddinter
from app.modules.safety.sources import MappingError


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Import the eight DDInter download files.")
    parser.add_argument("--dir", required=True, type=Path, help="folder with the 8 CSV files")
    parser.add_argument(
        "--retrieved",
        type=date.fromisoformat,
        help="download date (YYYY-MM-DD) shown as the source version; default: file date",
    )
    args = parser.parse_args(argv)

    with get_session_factory()() as db:
        try:
            report = import_ddinter(db, args.dir, args.retrieved)
        except (DataImportError, MappingError) as error:
            sys.exit(str(error))
        db.commit()

    print(f"Imported {report.version}")
    for item in report.files:
        print(f"  {item['name']}: {item['rows']} rows, sha256 {item['sha256']}")
    print(f"{report.drugs} drugs, {report.pairs} distinct pairs: {report.by_severity}")
    if report.kept_from_pages:
        print(f"Kept {report.kept_from_pages} pairs already read from DDInter drug pages.")
    if report.skipped_self_pairs:
        print(f"Skipped {report.skipped_self_pairs} rows that pair a drug with itself.")
    if report.level_conflicts:
        print(
            f"{len(report.level_conflicts)} pair(s) with different levels in two files "
            "(the more severe level was kept):"
        )
        for line in report.level_conflicts:
            print(f"  {line}")
    if report.ingredients_left_source:
        print(
            "No longer in DDInter (checks report them as not covered): "
            + ", ".join(report.ingredients_left_source)
        )


if __name__ == "__main__":
    main()

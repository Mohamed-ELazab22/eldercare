"""Import the cached DDInter 2.0 drug pages (M10, ADR-035) after
`python -m app.fetch_ddinter_pages`. Nothing is fetched here.

Run from backend/ with the virtual environment active, after the DDInter files and the
brand list:

    python -m app.import_ddinter_pages --dir D:/ElderCare-Data/ddinter2-pages/2026-12-28

Re-running replaces every page row. Re-importing the DDInter files afterwards keeps the
page rows (they are newer). Stored safety checks keep their own copy of what they
showed (BR-012).
"""

import argparse
import sys
from pathlib import Path

from app.core.database import get_session_factory
from app.modules.safety.importing import DataImportError
from app.modules.safety.importing_pages import import_ddinter_pages


def main() -> None:
    parser = argparse.ArgumentParser(description="Import cached DDInter 2.0 drug pages.")
    parser.add_argument("--dir", required=True, type=Path, help="one fetch folder")
    args = parser.parse_args()

    with get_session_factory()() as db:
        try:
            report = import_ddinter_pages(db, args.dir)
        except DataImportError as error:
            sys.exit(str(error))
        db.commit()

    print(f"Imported {report.version}: {report.drugs} drugs")
    print(
        f"Drug-drug: {report.drug_drug} pairs between known ingredients {report.by_severity};"
        f" in this import {report.replaced_file_rows} replaced a file row and"
        f" {report.new_pairs} had no file row"
    )
    print(f"Partners added as ingredients (in no downloaded file): {len(report.partners_added)}")
    print(f"Drug-food: {report.food} rows, {report.foods} foods")
    print(f"Drug-disease: {report.disease} rows, {report.diseases} diseases")
    print(f"Duplication: {report.duplication} rows (one per drug and class)")
    if report.duplicate_rows:
        print(f"Repeated rows merged (more severe kept): {report.duplicate_rows}")
    for title, lines in (
        ("Pairs listed with two different levels (more severe kept)", report.level_conflicts),
        ("Names that differ from ours", report.name_mismatches),
        ("Partners NOT stored (name clash)", report.partners_not_added),
        ("Drugs left without page coverage (a partner was not stored)", report.pages_not_complete),
    ):
        if lines:
            print(f"{title}: {len(lines)}")
            for line in lines[:20]:
                print(f"  {line}")


if __name__ == "__main__":
    main()

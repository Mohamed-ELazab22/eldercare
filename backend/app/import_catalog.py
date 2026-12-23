"""Import the curated Egyptian brand list (backend/data/egypt_brands.csv, 45 products,
team-verified; M5 decision 6 as changed on 2026-12-23). Run after app.import_ddinter.

Run from backend/ with the virtual environment active:

    python -m app.import_catalog
    python -m app.import_catalog --file <other.csv>

Every ingredient must be an exact DDInter name; unknown names stop the import. The report
lists ATC codes that the DDInter files contradict: such an ingredient is treated as not
covered until its row is fixed (M5 point C).
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from app.core.database import get_session_factory
from app.modules.safety.importing import DataImportError, import_catalog

BRAND_LIST = Path(__file__).resolve().parents[1] / "data" / "egypt_brands.csv"


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Import the curated brand list.")
    parser.add_argument("--file", type=Path, default=BRAND_LIST)
    args = parser.parse_args(argv)

    with get_session_factory()() as db:
        try:
            report = import_catalog(db, args.file)
        except DataImportError as error:
            sys.exit(str(error))
        db.commit()

    print(f"Imported {report.products} products ({report.version}).")
    if report.deactivated:
        print("Marked inactive (no longer in the list): " + ", ".join(report.deactivated))
    if report.atc_disagreements:
        print("ATC codes contradicted by the DDInter files (treated as not covered):")
        for line in report.atc_disagreements:
            print(f"  {line}")
    if report.atc_notes:
        print("Notes (safe; more pairs show as not covered):")
        for line in report.atc_notes:
            print(f"  {line}")


if __name__ == "__main__":
    main()

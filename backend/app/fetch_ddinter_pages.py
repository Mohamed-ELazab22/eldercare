"""Fetch DDInter 2.0's drug pages for the catalog's ingredients into a local cache
(M10, ADR-035). The cache is never committed.

Run from backend/ with the virtual environment active, after both imports:

    python -m app.fetch_ddinter_pages --out D:/ElderCare-Data/ddinter2-pages

The pages go to <out>/<fetch date>/ (today by default). One request at a time, at least
10 seconds apart; about 5 requests per ingredient, so about 36 minutes for 43
ingredients. Anything already in the folder is not fetched again, so after a stop the
same command carries on where it stopped. The first error stops the run (no retries);
wait and run it again later. When every ingredient is done, MANIFEST.json records the
date, the user agent and a checksum per file. Then import with
python -m app.import_ddinter_pages.
"""

import argparse
import sys
from datetime import date
from pathlib import Path

from app.core.database import get_session_factory
from app.coverage_report import catalog_ingredients
from app.modules.safety.ddinter_pages import (
    REQUEST_GAP_SECONDS,
    FetchError,
    UrllibTransport,
    fetch_drugs,
    write_manifest,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch DDInter 2.0 drug pages (ADR-035).")
    parser.add_argument("--out", required=True, type=Path, help="cache folder, outside the repo")
    parser.add_argument("--date", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()

    with get_session_factory()() as db:
        rows = catalog_ingredients(db)
    drug_ids = sorted({row.ddinter_id for row in rows if row.ddinter_id})
    missing = sorted(row.name for row in rows if not row.ddinter_id)
    folder = args.out / args.date.isoformat()
    print(
        f"{len(drug_ids)} catalog ingredients with a DDInter id -> {folder}"
        f" (at least {REQUEST_GAP_SECONDS:.0f} s between requests)"
    )
    if missing:
        print("No DDInter id, not fetched: " + ", ".join(missing))
    try:
        report = fetch_drugs(drug_ids, folder, UrllibTransport())
    except FetchError as error:
        sys.exit(f"Stopped: {error}. Nothing is retried; run the same command again later.")
    manifest = write_manifest(folder, drug_ids, args.date.isoformat())
    print(f"Done: {report.requests} requests, {report.from_cache} answers from the cache.")
    print(f"Manifest: {manifest}")


if __name__ == "__main__":
    main()

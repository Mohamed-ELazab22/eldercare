"""Backup and restore of the database and the stored files (M9; AC-11).

Run from backend/ with the virtual environment active. PostgreSQL's `pg_dump` and
`pg_restore` must be on PATH, or give their folder with --pg-bin (for example
"C:\\Program Files\\PostgreSQL\\17\\bin").

    python -m app.backup_db backup --out <folder>
        Makes <folder>/eldercare-<date>-<time>/ with:
        - database.dump  the whole database (pg_dump custom format, without owners);
        - files.zip      every file under STORAGE_DIR (documents, voice recordings);
        - manifest.json  when it was made and how many rows each table had.

    python -m app.backup_db restore --from <backup folder> --database <name> --confirm-restore
        Restores database.dump into the EXISTING, EMPTY database <name> (create it first,
        as the PostgreSQL administrator, owned by the app's role) and checks that every
        table has the row count written in the manifest. With --files-to <folder> it also
        unpacks files.zip there (the folder must not exist yet).

Safety rules:
- restore refuses the database the app is using (DATABASE_URL) and a target database
  that already has tables, so a restore drill can never overwrite live data; replacing
  the live database after a real loss is a manual step, described in README;
- files are never unpacked over STORAGE_DIR or into a folder that exists;
- the database password goes to pg_dump / pg_restore in the PGPASSWORD environment
  variable, never on the command line, and is never printed.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import zipfile
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL, make_url

from app.core import clock
from app.core.config import get_settings

DUMP = "database.dump"
FILES = "files.zip"
MANIFEST = "manifest.json"


class BackupError(Exception):
    pass


def tool(name: str, pg_bin: str | None) -> str:
    """The path of pg_dump / pg_restore, from --pg-bin or PATH."""
    if pg_bin:
        candidate = Path(pg_bin) / (name + (".exe" if os.name == "nt" else ""))
        if candidate.exists():
            return str(candidate)
        raise BackupError(f"{name} was not found in {pg_bin}.")
    found = shutil.which(name)
    if found is None:
        raise BackupError(f"{name} is not on PATH; give its folder with --pg-bin.")
    return found


def connection_args(url: URL, database: str | None = None) -> tuple[list[str], dict[str, str]]:
    """Command-line arguments and environment for the PostgreSQL tools. The password is
    only in the environment."""
    args = ["--host", url.host or "localhost", "--port", str(url.port or 5432)]
    if url.username:
        args += ["--username", url.username]
    args += ["--dbname", database or url.database or ""]
    env = dict(os.environ)
    if url.password:
        env["PGPASSWORD"] = url.password
    return args, env


def sync_url(database_url: str, database: str | None = None) -> URL:
    url = make_url(database_url)
    if database is not None:
        url = url.set(database=database)
    return url


def row_counts(url: URL) -> dict[str, int]:
    """Rows per table in the public schema (alembic_version included)."""
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            tables = sorted(inspect(connection).get_table_names())
            return {
                table: connection.execute(text(f'SELECT count(*) FROM "{table}"')).scalar_one()
                for table in tables
            }
    finally:
        engine.dispose()


def _run(command: list[str], env: dict[str, str]) -> None:
    result = subprocess.run(command, env=env, capture_output=True, text=True)
    if result.returncode != 0:
        # The tools print connection errors without the password.
        raise BackupError(f"{Path(command[0]).name} failed:\n{result.stderr.strip()}")


def backup(out: Path, pg_bin: str | None, now: datetime | None = None) -> Path:
    settings = get_settings()
    url = sync_url(settings.database_url)
    stamp = (now or clock.now()).astimezone().strftime("%Y%m%d-%H%M%S")
    target = out / f"eldercare-{stamp}"
    target.mkdir(parents=True, exist_ok=False)

    args, env = connection_args(url)
    _run([tool("pg_dump", pg_bin), *args, "--format=custom", "--no-owner",
          "--file", str(target / DUMP)], env)  # fmt: skip

    storage = Path(settings.storage_dir)
    file_count = 0
    with zipfile.ZipFile(target / FILES, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        if storage.exists():
            for path in sorted(p for p in storage.rglob("*") if p.is_file()):
                archive.write(path, path.relative_to(storage).as_posix())
                file_count += 1

    manifest = {
        "created_at": (now or clock.now()).isoformat(),
        "database": url.database,
        "files": file_count,
        "tables": row_counts(url),
    }
    (target / MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return target


def restore(
    source: Path,
    database: str,
    pg_bin: str | None,
    files_to: Path | None = None,
) -> dict[str, tuple[int, int]]:
    """Returns the tables whose row count differs from the manifest: {table: (expected,
    restored)}; empty means the restore matches."""
    settings = get_settings()
    live = sync_url(settings.database_url)
    if database == live.database:
        raise BackupError(
            f"Refusing to restore into {database}: it is the database the app uses. "
            "Restore into an empty database instead."
        )
    manifest = json.loads((source / MANIFEST).read_text(encoding="utf-8"))
    target = sync_url(settings.database_url, database)
    if row_counts(target):
        raise BackupError(f"Refusing to restore into {database}: it already has tables.")
    if files_to is not None:
        if files_to.exists():
            raise BackupError(f"Refusing to unpack files into {files_to}: it already exists.")
        if files_to.resolve() == Path(settings.storage_dir).resolve():
            raise BackupError("Refusing to unpack files over STORAGE_DIR.")

    args, env = connection_args(live, database)
    _run([tool("pg_restore", pg_bin), *args, "--no-owner", "--exit-on-error",
          str(source / DUMP)], env)  # fmt: skip

    if files_to is not None:
        with zipfile.ZipFile(source / FILES) as archive:
            archive.extractall(files_to)

    restored = row_counts(target)
    expected: dict[str, int] = manifest["tables"]
    return {
        table: (count, restored.get(table, -1))
        for table, count in expected.items()
        if restored.get(table, -1) != count
    }


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.backup_db", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("backup", help="back up the database and the stored files")
    make.add_argument("--out", type=Path, required=True)
    make.add_argument("--pg-bin")
    back = commands.add_parser("restore", help="restore a backup into an empty database")
    back.add_argument("--from", dest="source", type=Path, required=True)
    back.add_argument("--database", required=True)
    back.add_argument("--files-to", type=Path)
    back.add_argument("--pg-bin")
    back.add_argument("--confirm-restore", action="store_true")
    options = parser.parse_args(argv)

    try:
        if options.command == "backup":
            target = backup(options.out, options.pg_bin)
            manifest = json.loads((target / MANIFEST).read_text(encoding="utf-8"))
            print(f"Backup written to {target}")
            print(f"  {len(manifest['tables'])} tables, {manifest['files']} stored files")
            return
        if not options.confirm_restore:
            sys.exit("Add --confirm-restore to restore (into an empty database only).")
        differences = restore(options.source, options.database, options.pg_bin, options.files_to)
    except BackupError as error:
        sys.exit(str(error))
    if differences:
        print("Restored, but these tables differ from the manifest (expected, restored):")
        for table, (expected, restored) in differences.items():
            print(f"  {table}: {expected}, {restored}")
        sys.exit(1)
    print(f"Restored into {options.database}; every table matches the manifest.")


if __name__ == "__main__":
    main()

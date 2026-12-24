"""The backup / restore command (M9): connection arguments and its safety refusals.

The real pg_dump / pg_restore round trip is the restore drill in the M9 record; these
tests never run the PostgreSQL tools.
"""

import json
import zipfile
from pathlib import Path

import pytest

from app import backup_db
from app.core.config import get_settings


def test_password_goes_only_to_the_environment():
    url = backup_db.sync_url("postgresql+psycopg://app:s3cret@db.local:5433/eldercare")
    args, env = backup_db.connection_args(url, "eldercare_restore")
    assert "s3cret" not in " ".join(args)
    assert env["PGPASSWORD"] == "s3cret"
    assert args == [
        "--host", "db.local", "--port", "5433",
        "--username", "app", "--dbname", "eldercare_restore",
    ]  # fmt: skip


def test_tool_reports_a_missing_folder(tmp_path):
    with pytest.raises(backup_db.BackupError, match="pg_dump was not found"):
        backup_db.tool("pg_dump", str(tmp_path))


def _backup_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "eldercare-20261223-120000"
    folder.mkdir()
    (folder / backup_db.MANIFEST).write_text(json.dumps({"tables": {}}), encoding="utf-8")
    return folder


def test_restore_refuses_the_live_database(tmp_path):
    live = backup_db.sync_url(get_settings().database_url).database
    with pytest.raises(backup_db.BackupError, match="the database the app uses"):
        backup_db.restore(_backup_folder(tmp_path), live, None)


def test_restore_refuses_a_database_with_tables(tmp_path, monkeypatch):
    monkeypatch.setattr(backup_db, "row_counts", lambda url: {"users": 3})
    with pytest.raises(backup_db.BackupError, match="already has tables"):
        backup_db.restore(_backup_folder(tmp_path), "eldercare_restore", None)


def test_restore_refuses_an_existing_files_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(backup_db, "row_counts", lambda url: {})
    with pytest.raises(backup_db.BackupError, match="already exists"):
        backup_db.restore(_backup_folder(tmp_path), "eldercare_restore", None, tmp_path)


def test_restore_runs_pg_restore_and_compares_counts(tmp_path, monkeypatch):
    folder = _backup_folder(tmp_path)
    (folder / backup_db.MANIFEST).write_text(
        json.dumps({"tables": {"users": 3, "audit_logs": 9}}), encoding="utf-8"
    )
    with zipfile.ZipFile(folder / backup_db.FILES, "w") as archive:
        archive.writestr("documents/a.pdf", b"%PDF-synthetic")
    counts = iter([{}, {"users": 3, "audit_logs": 8}])
    monkeypatch.setattr(backup_db, "row_counts", lambda url: next(counts))
    monkeypatch.setattr(backup_db, "tool", lambda name, pg_bin: name)
    commands = []
    monkeypatch.setattr(backup_db, "_run", lambda command, env: commands.append(command))

    files = tmp_path / "restored-files"
    differences = backup_db.restore(folder, "eldercare_restore", None, files)

    assert commands[0][0] == "pg_restore"
    assert "eldercare_restore" in commands[0]
    assert (files / "documents" / "a.pdf").read_bytes() == b"%PDF-synthetic"
    assert differences == {"audit_logs": (9, 8)}


def test_restore_needs_confirmation(tmp_path):
    with pytest.raises(SystemExit, match="--confirm-restore"):
        backup_db.main(["restore", "--from", str(tmp_path), "--database", "eldercare_restore"])


def test_backup_writes_dump_files_and_manifest(tmp_path, monkeypatch):
    storage = tmp_path / "storage"
    (storage / "documents").mkdir(parents=True)
    (storage / "documents" / "x.pdf").write_bytes(b"%PDF-synthetic")
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_dir", storage)
    monkeypatch.setattr(backup_db, "tool", lambda name, pg_bin: name)
    monkeypatch.setattr(
        backup_db, "_run", lambda command, env: Path(command[-1]).write_bytes(b"dump")
    )
    monkeypatch.setattr(backup_db, "row_counts", lambda url: {"users": 3})

    target = backup_db.backup(tmp_path / "out", None)

    manifest = json.loads((target / backup_db.MANIFEST).read_text(encoding="utf-8"))
    assert manifest["files"] == 1
    assert manifest["tables"] == {"users": 3}
    assert (target / backup_db.DUMP).read_bytes() == b"dump"

"""Local file storage and the STORAGE_DIR setting (ADR-013, NFR-006)."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.adapters.storage import LocalStorage, StoredFileMissing
from app.core.config import REPO_ROOT, Settings


@pytest.fixture
def root(tmp_path):
    return tmp_path / "files"  # does not exist yet: save() creates it


def test_save_read_delete(root):
    storage = LocalStorage(root)
    key = storage.save(b"synthetic content")

    assert storage.read(key) == b"synthetic content"
    assert [path.name for path in root.iterdir()] == [key]  # random name, nothing left over

    storage.delete(key)
    assert list(root.iterdir()) == []
    storage.delete(key)  # already gone: not an error
    with pytest.raises(StoredFileMissing):
        storage.read(key)


def test_same_content_gets_different_names(root):
    storage = LocalStorage(root)
    assert storage.save(b"same") != storage.save(b"same")


@pytest.mark.parametrize("key", ["", "../secret", "a" * 31, "A" * 32, "a" * 32 + "\n", "a" * 33])
def test_keys_cannot_point_outside_the_folder(root, key):
    storage = LocalStorage(root)
    with pytest.raises(ValueError):
        storage.read(key)
    with pytest.raises(ValueError):
        storage.delete(key)


def test_failed_save_leaves_nothing_behind(root, monkeypatch):
    def full_disk(self, target):
        raise OSError("disk full")

    monkeypatch.setattr(Path, "replace", full_disk)
    with pytest.raises(OSError, match="disk full"):
        LocalStorage(root).save(b"data")
    assert list(root.iterdir()) == []


def _settings(storage_dir):
    # _env_file=None: ignore the developer's own .env.
    return Settings(
        _env_file=None,
        database_url="postgresql://x",
        jwt_secret_key="k" * 32,
        storage_dir=storage_dir,
    )


def test_absolute_folder_outside_the_repository_is_accepted(tmp_path):
    assert _settings(tmp_path / "files").storage_dir == (tmp_path / "files").resolve()


@pytest.mark.parametrize(
    "folder",
    ["uploads", "CHANGE_ME", REPO_ROOT, REPO_ROOT / "files", REPO_ROOT / "backend" / ".." / "x"],
)
def test_relative_or_repository_folders_are_refused(folder):
    with pytest.raises(ValidationError, match="STORAGE_DIR"):
        _settings(folder)


def test_storage_dir_is_required(monkeypatch):
    monkeypatch.delenv("STORAGE_DIR", raising=False)
    with pytest.raises(ValidationError, match="storage_dir"):
        Settings(_env_file=None, database_url="postgresql://x", jwt_secret_key="k" * 32)

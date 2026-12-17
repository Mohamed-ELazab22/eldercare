"""Private file storage (ADR-013, NFR-006).

Files live in one folder, STORAGE_DIR, outside the repository and outside anything a web
server publishes. The only way to a file is an endpoint that checked access first. Each
file gets a random name; its title, type and owner are in the database only, so the
folder by itself does not say whose file is whose.
"""

import re
import uuid
from pathlib import Path
from typing import Protocol

from app.core.config import get_settings

_KEY_RE = re.compile(r"[0-9a-f]{32}")


class StoredFileMissing(Exception):
    """The database knows this file, but it is not in storage."""


class StorageService(Protocol):
    """What the rest of the app may ask of any storage (local disk now, cloud later)."""

    def save(self, data: bytes) -> str:
        """Store the bytes and return the new storage key."""

    def read(self, key: str) -> bytes: ...

    def delete(self, key: str) -> None:
        """Delete a file. Deleting one that is already gone is not an error."""


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self._root = root

    def _path(self, key: str) -> Path:
        # Keys come from our own database, but check anyway: a key such as "../x" must
        # never reach a path outside the folder.
        if not _KEY_RE.fullmatch(key):
            raise ValueError("Invalid storage key")
        return self._root / key

    def save(self, data: bytes) -> str:
        self._root.mkdir(parents=True, exist_ok=True)
        key = uuid.uuid4().hex
        path = self._path(key)
        partial = path.with_suffix(".partial")
        try:
            partial.write_bytes(data)
            # The rename is atomic: a file under its final name is always complete.
            partial.replace(path)
        except OSError:
            partial.unlink(missing_ok=True)
            raise
        return key

    def read(self, key: str) -> bytes:
        try:
            return self._path(key).read_bytes()
        except FileNotFoundError as exc:
            raise StoredFileMissing from exc

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


def get_storage() -> StorageService:
    """FastAPI dependency. Tests replace it with a temporary folder."""
    return LocalStorage(get_settings().storage_dir)

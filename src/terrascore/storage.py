import hashlib
import os
import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from terrascore.config import Settings

_REPLACE_TRIES = 10
_SAFE = re.compile(r"[A-Za-z0-9_-]+")


@dataclass(frozen=True)
class SavedSource:
    sha256: str
    path: Path


def save_source(settings: Settings, client_id: str, content: bytes, ext: str) -> SavedSource:
    if not _SAFE.fullmatch(client_id):
        raise ValueError(f"unsafe client_id: {client_id!r}")
    if ext and not re.fullmatch(r"\.[A-Za-z0-9]+", ext):
        raise ValueError(f"unsafe extension: {ext!r}")
    digest = hashlib.sha256(content).hexdigest()
    path = settings.storage_dir / client_id / digest[:2] / f"{digest}{ext}"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_atomically(path, content, digest)
    return SavedSource(sha256=digest, path=path)


def _is_complete(path: Path, digest: str) -> bool:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest() == digest
    except OSError:
        return False


def _write_atomically(path: Path, content: bytes, digest: str) -> None:
    # A temp name per write, so concurrent writers never share or delete each other's file.
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_bytes(content)
        for attempt in range(_REPLACE_TRIES):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                # Windows refuses to replace a file another writer holds open. The name is the
                # content hash, so a complete file already there means this write is done.
                if _is_complete(path, digest):
                    return
                if attempt == _REPLACE_TRIES - 1:
                    raise
                time.sleep(0.005 * (attempt + 1))
    finally:
        tmp.unlink(missing_ok=True)


def read_source(path: Path) -> bytes:
    return Path(path).read_bytes()

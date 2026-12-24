import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path

from terrascore.config import Settings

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
        # Write then rename so a crash never leaves a partial file under the final name.
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(content)
        os.replace(tmp, path)
    return SavedSource(sha256=digest, path=path)


def read_source(path: Path) -> bytes:
    return Path(path).read_bytes()

import os
import threading
from pathlib import Path

import pytest

from terrascore.storage import read_source, save_source


def test_same_bytes_give_the_same_path(settings):
    a = save_source(settings, "c1", b"hello", ".pdf")
    b = save_source(settings, "c1", b"hello", ".pdf")
    assert a == b and read_source(a.path) == b"hello"


def test_different_bytes_differ(settings):
    assert (
        save_source(settings, "c1", b"a", ".pdf").path
        != save_source(settings, "c1", b"b", ".pdf").path
    )


def test_path_sits_under_the_client_folder(settings):
    s = save_source(settings, "c2", b"zzz", ".html")
    assert s.path == settings.storage_dir / "c2" / s.sha256[:2] / f"{s.sha256}.html"


def test_unsafe_client_id_rejected(settings):
    with pytest.raises(ValueError):
        save_source(settings, "../evil", b"x", ".pdf")


def _leftovers(settings, client):
    return [
        p for p in (settings.storage_dir / client).rglob("*") if p.is_file() and p.suffix == ".tmp"
    ]


def test_a_failed_write_leaves_no_temp_file_and_no_final_file(settings, monkeypatch):
    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        save_source(settings, "fail1", b"data-1", ".pdf")
    assert _leftovers(settings, "fail1") == []
    assert [p for p in (settings.storage_dir / "fail1").rglob("*.pdf")] == []


def test_two_writers_interleaving_on_the_same_content_both_succeed(settings, monkeypatch):
    real_replace = os.replace
    calls = []

    def replace(src, dst):
        calls.append(src)
        if len(calls) == 1:
            # A second writer runs to completion between the first one's write and its rename.
            save_source(settings, "race1", b"same", ".pdf")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", replace)
    saved = save_source(settings, "race1", b"same", ".pdf")
    assert read_source(saved.path) == b"same"
    assert len(set(map(str, calls))) == 2, "each write needs its own temp file"
    assert _leftovers(settings, "race1") == []


def test_replace_refused_by_another_writer_still_succeeds(settings, monkeypatch):
    # On Windows, os.replace raises PermissionError when the destination is held open.
    def replace(src, dst):
        dst_path = Path(dst)
        dst_path.write_bytes(b"held")
        raise PermissionError("in use")

    monkeypatch.setattr(os, "replace", replace)
    saved = save_source(settings, "held1", b"held", ".pdf")
    assert read_source(saved.path) == b"held"
    assert _leftovers(settings, "held1") == []


def test_replace_refused_and_no_complete_file_there_raises(settings, monkeypatch):
    def replace(src, dst):
        raise PermissionError("in use")

    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(PermissionError):
        save_source(settings, "held2", b"nope", ".pdf")
    assert _leftovers(settings, "held2") == []


def test_many_threads_writing_the_same_bytes_all_succeed(settings):
    errors = []

    def write():
        try:
            save_source(settings, "threads1", b"payload", ".pdf")
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=write) for _ in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == []
    assert _leftovers(settings, "threads1") == []

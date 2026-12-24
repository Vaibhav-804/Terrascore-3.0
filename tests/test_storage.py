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

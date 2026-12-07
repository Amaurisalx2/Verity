import io
import os
import stat
import tarfile
import zipfile

import pytest

from sei.config import load_config
from sei.ingest.archives import ArchiveError, extract_archive


def _cfg(**over):
    cfg = load_config()
    for k, v in over.items():
        setattr(cfg.ingest, k, v)
    return cfg


def _zip(path, members):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)


def test_zip_extracts_files_into_a_fresh_directory(tmp_path):
    _zip(tmp_path / "a.zip", {"data/r.csv": "a,b\n1,2\n", "code/x.py": "x = 1\n"})
    out = tmp_path / "out"
    rels = extract_archive(tmp_path / "a.zip", out, _cfg())
    assert sorted(rels) == ["code/x.py", "data/r.csv"]
    assert (out / "data" / "r.csv").read_text() == "a,b\n1,2\n"


def test_tar_gz_extracts(tmp_path):
    p = tmp_path / "a.tar.gz"
    with tarfile.open(p, "w:gz") as t:
        info = tarfile.TarInfo("d/x.txt")
        data = b"hello"
        info.size = len(data)
        t.addfile(info, io.BytesIO(data))
    rels = extract_archive(p, tmp_path / "out", _cfg())
    assert rels == ["d/x.txt"] and (tmp_path / "out" / "d" / "x.txt").read_bytes() == b"hello"


@pytest.mark.parametrize("name", ["../evil.txt", "a/../../evil.txt", "/abs/evil.txt", "C:/evil.txt", "a\\..\\..\\evil.txt"])
def test_zip_slip_and_absolute_paths_are_rejected_and_nothing_is_left_behind(tmp_path, name):
    _zip(tmp_path / "bad.zip", {"ok.txt": "fine", name: "evil"})
    out = tmp_path / "out"
    with pytest.raises(ArchiveError):
        extract_archive(tmp_path / "bad.zip", out, _cfg())
    assert not out.exists()
    assert not (tmp_path / "evil.txt").exists()


def test_zip_symlink_member_is_rejected(tmp_path):
    p = tmp_path / "link.zip"
    with zipfile.ZipFile(p, "w") as z:
        info = zipfile.ZipInfo("link")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        z.writestr(info, "/etc/passwd")
    with pytest.raises(ArchiveError, match="symlink"):
        extract_archive(p, tmp_path / "out", _cfg())


def test_tar_symlink_and_traversal_members_are_rejected(tmp_path):
    p = tmp_path / "bad.tar"
    with tarfile.open(p, "w") as t:
        info = tarfile.TarInfo("link")
        info.type = tarfile.SYMTYPE
        info.linkname = "/etc/passwd"
        t.addfile(info)
    with pytest.raises(ArchiveError):
        extract_archive(p, tmp_path / "out", _cfg())
    p2 = tmp_path / "slip.tar"
    with tarfile.open(p2, "w") as t:
        info = tarfile.TarInfo("../evil.txt")
        info.size = 1
        t.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(ArchiveError):
        extract_archive(p2, tmp_path / "out2", _cfg())


def test_compression_bomb_is_rejected_by_ratio(tmp_path):
    _zip(tmp_path / "bomb.zip", {"zeros.bin": b"\0" * 5_000_000})
    with pytest.raises(ArchiveError, match="compression ratio"):
        extract_archive(tmp_path / "bomb.zip", tmp_path / "out", _cfg())
    assert not (tmp_path / "out").exists()


def test_total_size_cap(tmp_path):
    _zip(tmp_path / "big.zip", {"a.bin": os.urandom(2000)})
    with pytest.raises(ArchiveError, match="exceeds"):
        extract_archive(tmp_path / "big.zip", tmp_path / "out", _cfg(max_archive_bytes=1000))


def test_file_count_cap(tmp_path):
    _zip(tmp_path / "many.zip", {f"f{i}.txt": "x" for i in range(5)})
    with pytest.raises(ArchiveError, match="files"):
        extract_archive(tmp_path / "many.zip", tmp_path / "out", _cfg(max_files_per_paper=3))


def test_member_larger_than_the_per_file_cap_is_rejected_from_its_header(tmp_path):
    p = tmp_path / "t.tar"
    with tarfile.open(p, "w") as t:
        info = tarfile.TarInfo("big.bin")
        data = os.urandom(5000)
        info.size = len(data)
        t.addfile(info, io.BytesIO(data))
    with pytest.raises(ArchiveError, match="larger than"):
        extract_archive(p, tmp_path / "out", _cfg(max_file_bytes=1000))


def test_destination_must_be_new(tmp_path):
    _zip(tmp_path / "a.zip", {"x.txt": "1"})
    (tmp_path / "out").mkdir()
    with pytest.raises(ArchiveError, match="already exists"):
        extract_archive(tmp_path / "a.zip", tmp_path / "out", _cfg())


def test_unsupported_format_is_reported(tmp_path):
    (tmp_path / "a.7z").write_bytes(b"7z")
    with pytest.raises(ArchiveError, match="unsupported"):
        extract_archive(tmp_path / "a.7z", tmp_path / "out", _cfg())

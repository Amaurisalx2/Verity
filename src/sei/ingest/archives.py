"""Hostile-archive-safe extraction (plan 14.1 'Hostile archives').

Extraction goes into a new, empty directory. Members with absolute paths, '..' segments, drive letters,
symlinks, hard links or device nodes are refused, and total size, per-file size, file count and
compression ratio are capped (config `ingest.*`). Any violation removes the partial output and raises
ArchiveError; the caller records a warning and continues with the rest of the paper.
"""

from __future__ import annotations

import re
import shutil
import stat
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

from sei.config import Config

_CHUNK = 1 << 20


class ArchiveError(Exception):
    """The archive is unsafe, too large or unsupported."""


def _check_name(name: str) -> str:
    norm = name.replace("\\", "/")
    if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
        raise ArchiveError(f"member {name!r} has an absolute path")
    parts = PurePosixPath(norm).parts
    if ".." in parts:
        raise ArchiveError(f"member {name!r} escapes the extraction directory")
    return norm.rstrip("/")


def _target(dest: Path, rel: str) -> Path:
    t = (dest / rel).resolve()
    if not t.is_relative_to(dest.resolve()):
        raise ArchiveError(f"member {rel!r} escapes the extraction directory")
    return t


class _Budget:
    def __init__(self, cfg: Config):
        self.max_total = cfg.ingest.max_archive_bytes
        self.max_file = cfg.ingest.max_file_bytes
        self.max_files = cfg.ingest.max_files_per_paper
        self.max_ratio = cfg.ingest.max_archive_compression_ratio
        self.total = 0
        self.files = 0

    def check_header(self, rel: str, size: int) -> None:
        if size > self.max_file:
            raise ArchiveError(f"member {rel!r} is larger than the per-file cap of {self.max_file} bytes")

    def preflight(self, archive_size: int, declared_total: int, n_files: int) -> None:
        if n_files > self.max_files:
            raise ArchiveError(f"archive holds {n_files} files, more than the cap of {self.max_files}")
        if declared_total > self.max_total:
            raise ArchiveError(f"archive expands to {declared_total} bytes, which exceeds the cap of {self.max_total}")
        if archive_size > 0 and declared_total / archive_size > self.max_ratio:
            raise ArchiveError(f"compression ratio {declared_total / archive_size:.0f} exceeds the cap of {self.max_ratio}")

    def copy(self, src, dst: Path, rel: str) -> None:
        written = 0
        with dst.open("wb") as out:
            while chunk := src.read(_CHUNK):
                written += len(chunk)
                self.total += len(chunk)
                if written > self.max_file or self.total > self.max_total:
                    raise ArchiveError(f"member {rel!r} expands beyond the size caps")
                out.write(chunk)
        self.files += 1


def _extract_zip(archive: Path, dest: Path, b: _Budget) -> list[str]:
    rels: list[str] = []
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        files = [i for i in infos if not i.is_dir()]
        b.preflight(archive.stat().st_size, sum(i.file_size for i in files), len(files))
        for i in infos:  # validate every member before writing anything
            rel = _check_name(i.filename)
            if (i.external_attr >> 16) & 0o170000 == stat.S_IFLNK:
                raise ArchiveError(f"member {i.filename!r} is a symlink")
            _target(dest, rel)
            if not i.is_dir():
                b.check_header(rel, i.file_size)
        for i in infos:
            rel = _check_name(i.filename)
            t = _target(dest, rel)
            if i.is_dir():
                t.mkdir(parents=True, exist_ok=True)
                continue
            t.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as src:
                b.copy(src, t, rel)
            rels.append(rel)
    return rels


def _extract_tar(archive: Path, dest: Path, b: _Budget) -> list[str]:
    rels: list[str] = []
    with tarfile.open(archive) as t:
        members = t.getmembers()
        files = [m for m in members if m.isfile()]
        b.preflight(archive.stat().st_size, sum(m.size for m in files), len(files))
        for m in members:
            rel = _check_name(m.name)
            if not (m.isfile() or m.isdir()):
                kind = "symlink" if m.issym() else "hard link" if m.islnk() else "special file"
                raise ArchiveError(f"member {m.name!r} is a {kind}")
            _target(dest, rel)
            if m.isfile():
                b.check_header(rel, m.size)
        for m in members:
            rel = _check_name(m.name)
            tgt = _target(dest, rel)
            if m.isdir():
                tgt.mkdir(parents=True, exist_ok=True)
                continue
            tgt.parent.mkdir(parents=True, exist_ok=True)
            src = t.extractfile(m)
            assert src is not None
            with src:
                b.copy(src, tgt, rel)
            rels.append(rel)
    return rels


def extract_archive(archive: Path, dest: Path, cfg: Config) -> list[str]:
    """Extract `archive` into the new directory `dest`; return the relative paths of the files written."""
    if dest.exists():
        raise ArchiveError(f"destination {dest} already exists")
    name = archive.name.lower()
    if name.endswith(".zip"):
        fn = _extract_zip
    elif name.endswith((".tar", ".tar.gz", ".tgz")):
        fn = _extract_tar
    else:
        raise ArchiveError(f"unsupported archive format: {archive.name}")
    dest.mkdir(parents=True)
    try:
        return fn(archive, dest, _Budget(cfg))
    except (zipfile.BadZipFile, tarfile.TarError, OSError, EOFError) as exc:
        shutil.rmtree(dest, ignore_errors=True)
        raise ArchiveError(f"{archive.name} could not be read: {exc}") from exc
    except ArchiveError:
        shutil.rmtree(dest, ignore_errors=True)
        raise

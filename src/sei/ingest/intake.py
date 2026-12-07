"""S0 Intake: one manifest per paper (plan S0).

Layouts, in priority order for a paper ID: an entry in `papers.yaml`, a folder named for the paper, loose
files sharing a prefix (`P01.pdf`, `P01_data.csv`, `P01_code.py`). Papers that need staging (a `papers.yaml`
mapping, loose files, or archives to extract) get a fresh directory under `work_dir`; their inputs are
never modified. Locator paths are relative to the manifest's `root`.

`papers.yaml`:
    papers:
      P01:
        main_pdf: pdfs/final.pdf        # relative to the input folder
        files: ["data/*.csv", "code/p01.py"]
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
from pathlib import Path

import yaml

from sei.config import Config
from sei.ingest.archives import ArchiveError, extract_archive
from sei.models.source import FileClass, ManifestFile, PaperManifest

_DATA_EXT = {".csv", ".tsv", ".xlsx", ".json"}
_CODE_EXT = {".py", ".r", ".ipynb", ".m", ".jl", ".do", ".sh"}
_ARCHIVE_SUFFIXES = (".zip", ".tar", ".tar.gz", ".tgz", ".gz", ".7z", ".rar")
_ENV_NAMES = {"requirements.txt", "environment.yml", "renv.lock", "dockerfile"}
_SEPARATORS = "_-."


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_archive(name: str) -> bool:
    return name.lower().endswith(_ARCHIVE_SUFFIXES)


def classify(rel_path: str, is_main_pdf: bool) -> FileClass:
    name = rel_path.rsplit("/", 1)[-1].lower()
    ext = os.path.splitext(name)[1]
    if ext == ".pdf":
        return "paper_pdf" if is_main_pdf else "supp_pdf"
    if name in _ENV_NAMES:
        return "environment"
    if name.startswith("readme"):
        return "readme"
    if _is_archive(name):
        return "archive"
    if ext in _DATA_EXT:
        return "data"
    if ext in _CODE_EXT:
        return "code"
    return "other"


def _pick_main_pdf(rel_paths: list[str], warnings: list[str]) -> str | None:
    root_pdfs = sorted(p for p in rel_paths if "/" not in p and p.lower().endswith(".pdf"))
    if not root_pdfs:
        return None
    if "paper.pdf" in root_pdfs:
        return "paper.pdf"
    if len(root_pdfs) > 1:
        warnings.append(f"multiple PDFs in the paper folder root and none named paper.pdf; using {root_pdfs[0]}")
    return root_pdfs[0]


def _walk(paper_dir: Path, warnings: list[str]) -> list[tuple[str, Path]]:
    found: list[tuple[str, Path]] = []

    def on_error(exc: OSError) -> None:
        warnings.append(f"could not list {exc.filename}: {exc.strerror}")

    for dirpath, dirnames, filenames in os.walk(paper_dir, followlinks=False, onerror=on_error):
        dirnames.sort()
        for d in list(dirnames):
            if (Path(dirpath) / d).is_symlink():
                dirnames.remove(d)
                warnings.append(f"directory symlink not followed: {(Path(dirpath) / d).relative_to(paper_dir).as_posix()}")
        for fn in sorted(filenames):
            full = Path(dirpath) / fn
            found.append((full.relative_to(paper_dir).as_posix(), full))
    return found


def intake_paper(paper_dir: Path, cfg: Config, extra_warnings: list[str] | None = None,
                 main_pdf: str | None = None) -> PaperManifest:
    warnings: list[str] = list(extra_warnings or [])
    found = _walk(paper_dir, warnings)
    if len(found) > cfg.ingest.max_files_per_paper:
        warnings.append(f"{len(found)} files exceed the cap of {cfg.ingest.max_files_per_paper}; "
                        f"the remainder were not listed")
        found = found[: cfg.ingest.max_files_per_paper]

    rels = [rel for rel, _ in found]
    main = main_pdf if main_pdf in rels else _pick_main_pdf(rels, warnings)
    files: list[ManifestFile] = []
    for rel, full in found:
        cls = classify(rel, rel == main)
        try:
            if full.is_symlink():
                files.append(ManifestFile(path=rel, cls=cls, size=0, sha256=None, status="unreadable",
                                          reason="symlink not followed"))
                continue
            size = full.stat().st_size
            if size > cfg.ingest.max_file_bytes:
                files.append(ManifestFile(path=rel, cls=cls, size=size, sha256=None, status="unreadable",
                                          reason=f"file larger than {cfg.ingest.max_file_bytes} bytes"))
                continue
            files.append(ManifestFile(path=rel, cls=cls, size=size, sha256=_sha256(full)))
        except OSError as exc:
            files.append(ManifestFile(path=rel, cls=cls, size=0, sha256=None, status="unreadable",
                                      reason=f"{type(exc).__name__}: {exc.strerror or exc}"))

    return PaperManifest(paper_id=paper_dir.name, root=str(paper_dir.resolve()), main_pdf=main,
                         files=files, warnings=warnings)


# --- staging and archives ---------------------------------------------------------------------

def _copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def _copy_tree(src: Path, dst: Path) -> None:
    """Copy regular files only; symlinks are never followed or recreated."""
    for dirpath, dirnames, filenames in os.walk(src, followlinks=False):
        dirnames[:] = [d for d in dirnames if not (Path(dirpath) / d).is_symlink()]
        for fn in filenames:
            s = Path(dirpath) / fn
            if not s.is_symlink():
                _copy_file(s, dst / s.relative_to(src))


def _archive_stem(name: str) -> str:
    low = name.lower()
    for suf in (".tar.gz", ".tgz", ".tar", ".zip", ".gz", ".7z", ".rar"):
        if low.endswith(suf):
            return name[: -len(suf)]
    return name


def _extract_archives_in(root: Path, cfg: Config) -> list[str]:
    """Extract every archive found in a staged paper directory next to the archive. Returns warnings."""
    warnings: list[str] = []
    archives = [(rel, p) for rel, p in _walk(root, warnings) if _is_archive(rel)]
    for rel, path in archives:
        dest = path.with_name(_archive_stem(path.name))
        if dest.exists():
            dest = path.with_name(_archive_stem(path.name) + "_extracted")
        try:
            extracted = extract_archive(path, dest, cfg)
        except ArchiveError as exc:
            warnings.append(f"{rel}: archive not extracted: {exc}")
            continue
        for member in extracted:
            if _is_archive(member):
                warnings.append(f"{dest.relative_to(root).as_posix()}/{member}: nested archive not extracted")
    return warnings


def _has_archive(folder: Path) -> bool:
    return any(_is_archive(fn) for _, _, names in os.walk(folder, followlinks=False) for fn in names)


def _load_yaml(input_dir: Path, run_warnings: list[str]) -> dict[str, dict]:
    path = input_dir / "papers.yaml"
    if not path.is_file():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        papers = data["papers"]
        if not isinstance(papers, dict):
            raise ValueError("'papers' must be a mapping of paper ID to entry")
        out: dict[str, dict] = {}
        for pid, entry in papers.items():
            if not isinstance(entry, dict):
                run_warnings.append(f"papers.yaml: entry {pid!r} is not a mapping and was skipped")
                continue
            out[str(pid)] = entry
        return out
    except Exception as exc:  # noqa: BLE001 - malformed user file: warn and fall back to auto-detection
        run_warnings.append(f"papers.yaml could not be used ({type(exc).__name__}: {exc}); "
                            f"falling back to automatic detection")
        return {}


def _resolve_yaml_paths(input_dir: Path, patterns: list[str], warnings: list[str]) -> list[Path]:
    base = input_dir.resolve()
    out: list[Path] = []
    for pat in patterns:
        norm = pat.replace("\\", "/")
        if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm) or ".." in norm.split("/"):
            warnings.append(f"papers.yaml: {pat!r} points outside the input folder and was refused")
            continue
        matches = [p for p in sorted(input_dir.glob(norm))
                   if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(base)]
        if not matches:
            warnings.append(f"papers.yaml: listed file not found: {pat}")
        out += matches
    return out


def _stage(work_dir: Path | None, paper_id: str) -> Path:
    if work_dir is None:
        raise ValueError("work_dir is required for layouts that need staging (papers.yaml, loose files, archives)")
    dest = work_dir / paper_id
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    return dest


def _loose_groups(input_dir: Path, run_warnings: list[str]) -> dict[str, list[Path]]:
    files = sorted(p for p in input_dir.iterdir()
                   if p.is_file() and not p.is_symlink() and not p.name.startswith(".") and p.name != "papers.yaml")
    pdfs = {p.stem: p for p in files if p.suffix.lower() == ".pdf"}
    stems = [s for s in pdfs if not any(s != t and s.startswith(t) and s[len(t)] in _SEPARATORS for t in pdfs)]
    groups: dict[str, list[Path]] = {s: [] for s in stems}
    for p in files:
        owners = [s for s in stems if p.stem == s or p.name.startswith(tuple(s + c for c in _SEPARATORS))]
        if owners:
            groups[max(owners, key=len)].append(p)
        else:
            run_warnings.append(f"ignored loose file {p.name!r}: it does not share a prefix with any PDF")
    return groups


def intake(input_dir: Path, cfg: Config, only: list[str] | None = None,
           work_dir: Path | None = None) -> tuple[list[PaperManifest], list[str]]:
    """Return (paper manifests, run-level warnings). Paper IDs are never regenerated."""
    run_warnings: list[str] = []
    papers: dict[str, PaperManifest] = {}

    def wanted(pid: str) -> bool:
        return only is None or pid in only

    # 1. papers.yaml entries
    yaml_entries = _load_yaml(input_dir, run_warnings)
    claimed_top: set[str] = set()
    for pid, entry in yaml_entries.items():
        if not wanted(pid):
            continue
        warns: list[str] = []
        patterns = [str(x) for x in (entry.get("files") or [])]
        main_rel = entry.get("main_pdf")
        paths = _resolve_yaml_paths(input_dir, ([str(main_rel)] if main_rel else []) + patterns, warns)
        root = _stage(work_dir, pid)
        base = input_dir.resolve()
        for p in dict.fromkeys(paths):
            _copy_file(p, root / p.resolve().relative_to(base))
            claimed_top.add(p.resolve().relative_to(base).parts[0])
        warns += _extract_archives_in(root, cfg)
        main = Path(str(main_rel)).as_posix() if main_rel else None
        papers[pid] = intake_paper(root, cfg, warns, main_pdf=main)

    if yaml_entries and only is None:  # exclusive mapping: say what it leaves out (every paper must be reviewed)
        for entry in sorted(input_dir.iterdir()):
            if entry.name.startswith(".") or entry.name == "papers.yaml" or entry.name in claimed_top:
                continue
            has_pdf = (entry.suffix.lower() == ".pdf" if entry.is_file() else
                       any(fn.lower().endswith(".pdf") for _, _, fns in os.walk(entry) for fn in fns))
            if has_pdf:
                run_warnings.append(f"{entry.name!r} contains a PDF but is not listed in papers.yaml, so it was skipped")
    # 2. folder-per-paper (skipped when papers.yaml defines the papers: it overrides auto-detection)
    entries = [] if yaml_entries else sorted(p for p in input_dir.iterdir() if not p.name.startswith("."))
    for entry in entries:
        if not (entry.is_dir() and not entry.is_symlink()) or not wanted(entry.name):
            continue
        if _has_archive(entry):
            root = _stage(work_dir, entry.name)
            _copy_tree(entry, root)
            papers[entry.name] = intake_paper(root, cfg, _extract_archives_in(root, cfg))
        else:
            papers[entry.name] = intake_paper(entry, cfg)

    # 3. loose files sharing a prefix (also skipped when papers.yaml is in use)
    for pid, group in ({} if yaml_entries else _loose_groups(input_dir, run_warnings)).items():
        if not wanted(pid):
            continue
        if pid in papers:
            run_warnings.append(f"duplicate paper ID {pid!r}: loose files were ignored because a folder or "
                                f"papers.yaml entry already defines it")
            continue
        root = _stage(work_dir, pid)
        for p in group:
            _copy_file(p, root / p.name)
        papers[pid] = intake_paper(root, cfg, _extract_archives_in(root, cfg), main_pdf=f"{pid}.pdf")

    if only:
        for pid in sorted(set(only) - set(papers)):
            run_warnings.append(f"requested paper {pid!r} not found in {input_dir}")
    return sorted(papers.values(), key=lambda p: p.paper_id), run_warnings

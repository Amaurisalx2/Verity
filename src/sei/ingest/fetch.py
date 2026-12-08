"""Obtain the data and code a paper itself cites (hackathon rule 5(a)(ii)).

Only identifiers the paper names are fetched: a GitHub repository, or a Zenodo, Figshare or OSF record. Nothing is
searched for, and no review, correction or comment by other people is ever requested (rule 5(b)). Every request goes to
a fixed list of hosts over https, with size and count limits; redirects are followed only within that list. A resource
that cannot be fetched is reported with its reason, never skipped silently.
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from sei.config import Config
from sei.ingest.archives import ArchiveError, extract_archive
from sei.models.source import Identifier

ALLOWED_HOSTS = {
    "api.github.com", "codeload.github.com", "github.com", "zenodo.org", "api.figshare.com", "ndownloader.figshare.com",
    "figshare.com", "api.osf.io", "osf.io", "files.osf.io", "files.de-1.osf.io", "files.us.osf.io",
}
_KEEP_EXT = {".csv", ".tsv", ".xlsx", ".xls", ".json", ".txt", ".md", ".py", ".r", ".rmd", ".ipynb", ".m", ".jl", ".do",
             ".sh", ".zip", ".tar", ".gz", ".tgz", ".yml", ".yaml", ".lock"}
_MAX_RESOURCES = 4
_REDIRECTS = 4


@dataclass
class FetchedFile:
    path: str  # relative to the fetched folder
    url: str
    bytes: int


@dataclass
class FetchReport:
    files: list[FetchedFile] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (what, reason)

    @property
    def notes(self) -> list[str]:
        out = []
        if self.files:
            out.append(f"Fetched {len(self.files)} file(s) the paper cites: "
                       + ", ".join(f"{f.path} from {f.url}" for f in self.files[:6])
                       + (f" and {len(self.files) - 6} more" if len(self.files) > 6 else "") + ".")
        out += [f"Cited resource {what} was not fetched: {why}." for what, why in self.skipped]
        return out


def _client() -> httpx.Client:
    return httpx.Client(timeout=30.0, follow_redirects=False, headers={"User-Agent": "Verity-paper-review/1.0"})


def _check_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https" or (parts.hostname or "") not in ALLOWED_HOSTS:
        raise ValueError(f"host {parts.hostname or url!r} is not on the list of repositories Verity may contact")


def _get(client: httpx.Client, url: str, *, stream_to: Path | None = None, limit: int) -> httpx.Response:
    """GET with manual redirects inside the allowed hosts; a download larger than `limit` bytes is refused."""
    for _ in range(_REDIRECTS + 1):
        _check_url(url)
        with client.stream("GET", url) as resp:
            if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get("location"):
                url = str(httpx.URL(url).join(resp.headers["location"]))
                continue
            resp.raise_for_status()
            declared = int(resp.headers.get("content-length") or 0)
            if declared > limit:
                raise ValueError(f"file is {declared} bytes, over the limit of {limit}")
            body = bytearray()
            f = stream_to.open("wb") if stream_to else None
            try:
                total = 0
                for chunk in resp.iter_bytes():
                    total += len(chunk)
                    if total > limit:
                        raise ValueError(f"download exceeded the limit of {limit} bytes")
                    (f.write(chunk) if f else body.extend(chunk))
            finally:
                if f:
                    f.close()
            out = httpx.Response(200, content=bytes(body))
            out.extensions["bytes"] = total
            return out
    raise ValueError("too many redirects")


def _safe_name(name: str) -> str:
    return re.sub(r"[^\w.\-]+", "_", name.strip().replace("\\", "/").rsplit("/", 1)[-1]) or "file"


def _download(client: httpx.Client, url: str, dest: Path, limit: int) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    return int(_get(client, url, stream_to=dest, limit=limit).extensions["bytes"])


def _unpack(path: Path, cfg: Config) -> bool:
    """Replace an archive by its extracted contents (same checks as supplied archives). False when it could not be read."""
    target = path.with_name(path.name + ".d")
    try:
        extract_archive(path, target, cfg)
    except ArchiveError:
        shutil.rmtree(target, ignore_errors=True)
        return False
    path.unlink()
    return True


def _record_files(client: httpx.Client, ident: Identifier) -> tuple[str, list[tuple[str, str, int]]]:
    """(label, [(file name, download url, size)]) for a data record."""
    v = ident.value
    if ident.type == "zenodo":
        rid = re.search(r"(\d+)$", v).group(1)  # type: ignore[union-attr]
        data = _get(client, f"https://zenodo.org/api/records/{rid}", limit=5_000_000).json()
        files = data.get("files") or []
        return f"zenodo record {rid}", [(f.get("key") or f.get("filename") or "file",
                                        (f.get("links") or {}).get("self") or f"https://zenodo.org/api/records/{rid}/files/{f.get('key')}/content",
                                        int(f.get("size") or 0)) for f in files]
    if ident.type == "figshare":
        m = re.search(r"(\d{5,})(?:\.v\d+)?$", v) or re.search(r"/(\d{5,})(?:/\d+)?$", v)
        if not m:
            raise ValueError("no article number found in the identifier")
        data = _get(client, f"https://api.figshare.com/v2/articles/{m.group(1)}", limit=5_000_000).json()
        return f"figshare article {m.group(1)}", [(f["name"], f["download_url"], int(f.get("size") or 0))
                                                  for f in data.get("files") or []]
    if ident.type == "osf":
        data = _get(client, f"https://api.osf.io/v2/nodes/{v}/files/osfstorage/", limit=5_000_000).json()
        return f"osf project {v}", [((d.get("attributes") or {}).get("name", "file"), (d.get("links") or {}).get("download", ""),
                                     int((d.get("attributes") or {}).get("size") or 0))
                                    for d in data.get("data") or [] if (d.get("attributes") or {}).get("kind") == "file"]
    raise ValueError(f"{ident.type} records cannot be downloaded automatically")


def adopt_fetched(pm, fetched: Path, material: Path, cfg: Config) -> None:
    """Make the downloads part of the paper's material without touching the input folder: copy the paper's folder to
    `material`, add the downloads under `fetched/`, and list the files again. Mutates `pm` in place."""
    from sei.ingest.intake import _copy_tree, intake_paper

    _copy_tree(Path(pm.root), material)
    _copy_tree(fetched, material / "fetched")
    fresh = intake_paper(material, cfg, main_pdf=pm.main_pdf)
    pm.root, pm.files = fresh.root, fresh.files
    pm.warnings = list(pm.warnings) + [w for w in fresh.warnings if w not in pm.warnings]


def fetch_resources(identifiers: list[Identifier], dest: Path, cfg: Config, *, want_data: bool, want_code: bool,
                    client: httpx.Client | None = None) -> FetchReport:
    """Download what the paper cites into `dest`: repositories only when code is missing, data records only when data is
    missing. Limits come from `cfg.fetch`."""
    fc = cfg.fetch
    report = FetchReport()
    todo = [i for i in identifiers if (i.type == "github" and want_code) or (i.type in ("zenodo", "figshare", "osf") and want_data)]
    skipped_types = [i for i in identifiers if i.type in ("dryad", "geo") and want_data]
    for i in skipped_types:
        report.skipped.append((f"{i.type} {i.value}", "this repository needs an account or special tooling, so it was not downloaded"))
    if not todo:
        return report
    own = client is None
    client = client or _client()
    budget = fc.max_total_bytes
    try:
        for ident in todo[:_MAX_RESOURCES]:
            label = f"{ident.type} {ident.value}"
            try:
                if ident.type == "github":
                    m = re.match(r"github\.com/([\w.\-]+)/([\w.\-]+?)(?:\.git)?$", ident.value, re.IGNORECASE)
                    if not m:
                        raise ValueError("not a repository address")
                    base = dest / f"github_{m.group(1)}_{m.group(2)}"
                    archive = base.with_suffix(".zip")
                    size = _download(client, f"https://api.github.com/repos/{m.group(1)}/{m.group(2)}/zipball", archive,
                                     min(fc.max_file_bytes, budget))
                    budget -= size
                    if not _unpack(archive, cfg):
                        raise ValueError("the repository archive could not be unpacked safely")
                    report.files.append(FetchedFile(path=base.name + ".zip.d", url=f"https://{ident.value}", bytes=size))
                    continue
                label, files = _record_files(client, ident)
                files = [f for f in files if Path(f[0]).suffix.lower() in _KEEP_EXT and f[1]]
                if not files:
                    raise ValueError("the record lists no data or code files")
                if sum(f[2] for f in files) > budget:
                    raise ValueError(f"the record is larger than the {fc.max_total_bytes} byte limit")
                for name, url, _ in files[: fc.max_files_per_record]:
                    target = dest / f"{ident.type}_{_safe_name(ident.value)}" / _safe_name(name)
                    size = _download(client, url, target, min(fc.max_file_bytes, budget))
                    budget -= size
                    if target.suffix.lower() in (".zip", ".tar", ".tgz") or target.name.lower().endswith(".tar.gz"):
                        _unpack(target, cfg)
                    report.files.append(FetchedFile(path=f"{ident.type}_{_safe_name(ident.value)}/{target.name}", url=url, bytes=size))
            except (httpx.HTTPError, ValueError, OSError, KeyError, AttributeError) as exc:
                report.skipped.append((label, str(exc)[:200]))
    finally:
        if own:
            client.close()
    return report

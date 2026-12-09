import argparse
import hashlib
import json
import sys
from pathlib import Path

import httpx

MANIFEST = Path(__file__).with_name("manifest.json")
DEFAULT_DIR = Path("runs/real_pdfs")


def load_manifest(path: Path = MANIFEST) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["papers"]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_entry(entry: dict, directory: Path) -> str | None:
    """None when the file exists and matches the manifest hash; otherwise a reason."""
    path = directory / f"{entry['paper_id']}.pdf"
    if not path.is_file():
        return f"missing {path}"
    digest = sha256_file(path)
    if digest != entry["sha256"]:
        return f"sha256 mismatch for {path.name}: {digest[:16]} != {entry['sha256'][:16]}"
    return None


def download_entry(entry: dict, directory: Path) -> str:
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{entry['paper_id']}.pdf"
    tmp = target.with_suffix(".pdf.part")
    headers = {"User-Agent": "Verity/0.1 (paper manifest)"}
    with httpx.stream("GET", entry["url"], follow_redirects=True, timeout=120, headers=headers) as resp:
        resp.raise_for_status()
        with tmp.open("wb") as fh:
            for chunk in resp.iter_bytes(1 << 20):
                fh.write(chunk)
    digest = sha256_file(tmp)
    if digest != entry["sha256"]:
        tmp.unlink(missing_ok=True)
        raise ValueError(f"{entry['paper_id']}: downloaded sha256 {digest} does not match manifest")
    tmp.replace(target)
    return str(target)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download and verify the real-paper corpus")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--download", action="store_true", help="download missing or bad files")
    parser.add_argument("--verify", action="store_true", help="verify existing files against the manifest")
    parser.add_argument("--only", help="comma-separated paper ids")
    args = parser.parse_args(argv)
    only = set(args.only.split(",")) if args.only else None
    entries = [e for e in load_manifest() if only is None or e["paper_id"] in only]
    failures = 0
    for entry in entries:
        pid = entry["paper_id"]
        if args.download:
            try:
                path = download_entry(entry, args.dir)
                print(f"{pid:20} downloaded {path}")
            except Exception as exc:  # noqa: BLE001 - report and continue
                print(f"{pid:20} DOWNLOAD FAILED {type(exc).__name__}: {exc}")
                failures += 1
                continue
        problem = verify_entry(entry, args.dir)
        if problem:
            print(f"{pid:20} INVALID {problem}")
            failures += 1
        else:
            print(f"{pid:20} ok {entry['sha256'][:16]} {entry['layout']}")
    if args.verify or not args.download:
        return 1 if failures else 0
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

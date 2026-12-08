"""S4c sandbox execution (plan 7.4, 14.2). Supplied code runs only inside a Docker container.

One fresh container per script run, from a prebuilt image: no network, read-only root filesystem, all
capabilities dropped, `no-new-privileges`, non-root user, process, memory and CPU limits, a small tmpfs, and
only a COPY of the paper's supplied files mounted as the working directory. The Docker socket, the
repository and credentials are never mounted. The host enforces the wall-clock limit and kills the container.
If Docker or the image is missing, nothing runs: there is no fallback to the host (invariant, plan 14.2).
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from sei.config import SandboxConfig

_TEXT_OUT = (".csv", ".tsv", ".txt", ".json", ".log")
_MAX_NEW_FILES = 50
_MAX_FILE_BYTES = 1_000_000
_NO_MODULE = re.compile(r"ModuleNotFoundError: No module named '([^']+)'")
_NO_FILE = re.compile(r"(?:FileNotFoundError|OSError)[^\n]*No such file or directory: '([^']+)'")
_R_NO_PACKAGE = re.compile(r"there is no package called [‘'\"]([^’'\"]+)[’'\"]")
_R_NO_FILE = re.compile(r"cannot open file '([^']+)': No such file or directory")
_IMPORT_ERR = re.compile(r"ImportError: cannot import name '([^']+)' from '([^']+)'")


class SandboxUnavailable(RuntimeError):
    """Docker, its daemon or the sandbox image is not available; nothing was run."""


@dataclass
class RunOutcome:
    script: str
    exit_code: int | None
    stdout: str
    stderr: str
    seconds: float
    timed_out: bool = False
    output_truncated: bool = False
    new_files: dict[str, str] = field(default_factory=dict)  # relative path -> text (text outputs only)
    file_hashes: dict[str, str] = field(default_factory=dict)  # every new or changed file -> sha256
    category: str | None = None  # None when the script ran to completion
    reason: str | None = None  # neutral explanation of the category

    @property
    def ok(self) -> bool:
        return self.category is None


def sandbox_status(cfg: SandboxConfig) -> tuple[bool, str]:
    """(usable, reason). Checks the docker client, the daemon and the image; never runs paper code."""
    try:
        r = subprocess.run(["docker", "image", "inspect", cfg.image, "--format", "{{.Id}}"], capture_output=True,
                           text=True, timeout=30)
    except FileNotFoundError:
        return False, "sandbox_unavailable: the docker command is not installed"
    except subprocess.TimeoutExpired:
        return False, "sandbox_unavailable: docker did not answer within 30 seconds"
    if r.returncode == 0:
        return True, "ok"
    err = (r.stderr or "").lower()
    if "no such image" in err or "no such object" in err:
        return False, f"sandbox_unavailable: the image {cfg.image} is not built (run `sei build-sandbox`)"
    return False, "sandbox_unavailable: the docker daemon is not running"


def build_image(cfg: SandboxConfig, context: Path) -> int:
    return subprocess.run(["docker", "build", "-t", cfg.image, str(context)]).returncode


def _hash_tree(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and not p.is_symlink():
            out[p.relative_to(root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def stage_workdir(paper_root: Path, rel_files: list[str], dest: Path) -> None:
    """Copy the supplied files (regular files inside the paper folder only) into a fresh directory."""
    base = paper_root.resolve()
    for rel in rel_files:
        src = (base / rel)
        if src.is_symlink() or not src.is_file() or not src.resolve().is_relative_to(base):
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)


def classify_failure(exit_code: int | None, stderr: str, timed_out: bool, timeout_s: int,
                     truncated: bool) -> tuple[str, str] | None:
    """(category, neutral reason) for a run that did not complete, else None."""
    if timed_out:
        return "timeout", f"it did not finish within {timeout_s} seconds"
    if truncated:
        return "resource", "it produced more output than the review environment allows"
    if exit_code == 0:
        return None
    if exit_code in (125, 126) and "docker" in stderr.lower():
        return "sandbox_unavailable", "the container could not be started"
    if exit_code == 137:
        return "resource", "it was stopped for exceeding the memory limit of the review environment"
    if m := _R_NO_PACKAGE.search(stderr):
        return "missing_dependency", f"the R package {m.group(1)} is not available in the review environment"
    if m := _R_NO_FILE.search(stderr):
        return "missing_data_file", f"the file {m.group(1)} is not among the supplied files"
    if m := _NO_MODULE.search(stderr):
        return "missing_dependency", f"the package {m.group(1).split('.')[0]} is not available in the review environment"
    if m := _NO_FILE.search(stderr):
        return "missing_data_file", f"the file {m.group(1)} is not among the supplied files"
    if m := _IMPORT_ERR.search(stderr):
        return "missing_dependency", f"{m.group(1)} cannot be imported from {m.group(2)} in the review environment"
    last = next((ln for ln in reversed(stderr.strip().splitlines()) if ln.strip()), "no error message")
    return "runtime_error", f"it stopped with an error ({last.strip()[:200]})"


def _read_capped(path: Path, cap: int) -> tuple[str, bool]:
    with path.open("rb") as fh:
        data = fh.read(cap + 1)
    return data[:cap].decode("utf-8", errors="replace"), len(data) > cap


def run_script(paper_root: Path, rel_files: list[str], script: str, cfg: SandboxConfig, timeout_s: int) -> RunOutcome:
    """Run one script in a fresh container with a fresh copy of the supplied files."""
    ok, why = sandbox_status(cfg)
    if not ok:
        raise SandboxUnavailable(why)
    work = Path(tempfile.mkdtemp(prefix="sei-work-"))
    logs = Path(tempfile.mkdtemp(prefix="sei-logs-"))
    name = f"sei-run-{uuid.uuid4().hex[:12]}"
    try:
        stage_workdir(paper_root, rel_files, work)
        work.chmod(0o777)
        for p in work.rglob("*"):
            p.chmod(0o777 if p.is_dir() else 0o666)
        before = _hash_tree(work)
        out_path, err_path = logs / "stdout", logs / "stderr"
        cmd = ["docker", "run", "--rm", "--name", name, "--network", "none", "--read-only", "--cap-drop", "ALL",
               "--security-opt", "no-new-privileges", "--user", "65534:65534", "--pids-limit", str(cfg.pids_limit),
               "--memory", cfg.memory, "--memory-swap", cfg.memory, "--cpus", str(cfg.cpus),
               "--tmpfs", "/tmp:rw,size=256m", "-v", f"{work}:/work:rw", "-w", "/work", cfg.image,
               *(["Rscript", script] if script.lower().endswith(".r") else ["python", script])]
        started = time.monotonic()
        timed_out = overflow = False
        with out_path.open("wb") as fo, err_path.open("wb") as fe:
            proc = subprocess.Popen(cmd, stdout=fo, stderr=fe, stdin=subprocess.DEVNULL)
            while proc.poll() is None:
                if time.monotonic() - started > timeout_s:
                    timed_out = True
                elif out_path.stat().st_size > 4 * cfg.max_output_bytes or err_path.stat().st_size > 4 * cfg.max_output_bytes:
                    overflow = True
                if timed_out or overflow:
                    subprocess.run(["docker", "kill", name], capture_output=True, timeout=30)
                    try:
                        proc.wait(timeout=30)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    break
                time.sleep(0.2)
        seconds = time.monotonic() - started
        stdout, t1 = _read_capped(out_path, cfg.max_output_bytes)
        stderr, t2 = _read_capped(err_path, cfg.max_output_bytes)
        after = _hash_tree(work)
        changed = {p: h for p, h in after.items() if before.get(p) != h}
        texts: dict[str, str] = {}
        for p in sorted(changed)[:_MAX_NEW_FILES]:
            f = work / p
            if p.lower().endswith(_TEXT_OUT) and f.stat().st_size <= _MAX_FILE_BYTES:
                texts[p] = f.read_text(encoding="utf-8", errors="replace")
        exit_code = proc.returncode
        failure = classify_failure(exit_code, stderr, timed_out, timeout_s, overflow or t1 or t2)
        return RunOutcome(script=script, exit_code=exit_code, stdout=stdout, stderr=stderr, seconds=seconds,
                          timed_out=timed_out, output_truncated=t1 or t2 or overflow, new_files=texts,
                          file_hashes=changed, category=failure[0] if failure else None,
                          reason=failure[1] if failure else None)
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=30)
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(logs, ignore_errors=True)

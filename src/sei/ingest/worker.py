"""Run untrusted-file parsing in a separate process with a timeout (plan 14.1 'Malformed or exploit PDFs').

A crash, hang or memory blow-up in a PDF library fails that one file's ingest, never the run.
The memory limit uses `resource.setrlimit` and therefore applies on POSIX only; the timeout applies
everywhere. Children use the `spawn` start method so they inherit nothing from the parent.
"""

from __future__ import annotations

import multiprocessing as mp
import time
from typing import Callable

from sei.config import Config


class WorkerError(Exception):
    """The isolated worker failed, crashed or timed out."""


def _limit_memory(memory_mb: int) -> None:
    try:
        import resource  # POSIX only
    except ImportError:
        return
    limit = memory_mb * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))


def _child(conn, target: Callable[..., str], args: tuple, memory_mb: int) -> None:
    try:
        _limit_memory(memory_mb)
        conn.send(("ok", target(*args)))
    except BaseException as exc:  # report every failure to the parent instead of dying silently
        conn.send(("error", f"{type(exc).__name__}: {exc}"[:500]))
    finally:
        conn.close()


def run_isolated(target: Callable[..., str], args: tuple, timeout: float, memory_mb: int = 2048) -> str:
    """Call `target(*args)` (a top-level function returning a string) in a child process."""
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe(duplex=False)
    proc = ctx.Process(target=_child, args=(child, target, args, memory_mb), daemon=True)
    proc.start()
    child.close()
    try:
        deadline = time.monotonic() + timeout
        while not parent.poll(0.25):
            if not proc.is_alive():
                if parent.poll(0):
                    break
                raise WorkerError(f"worker exited before returning a result (exit code {proc.exitcode})")
            if time.monotonic() >= deadline:
                raise WorkerError(f"worker timed out after {timeout:g} s")
        try:
            status, payload = parent.recv()
        except EOFError:
            proc.join(5)
            raise WorkerError(f"worker exited unexpectedly (exit code {proc.exitcode})") from None
        if status != "ok":
            raise WorkerError(payload)
        return payload
    finally:
        if proc.is_alive():
            proc.kill()
        proc.join(5)
        parent.close()


def _parse_pdf_json(path: str, paper_id: str, rel: str, cfg_json: str, is_main: bool) -> str:
    from sei.ingest.pdf import parse_pdf

    cfg = Config.model_validate_json(cfg_json)
    return parse_pdf(path, paper_id, rel, cfg, is_main=is_main).model_dump_json()


def parse_pdf_isolated(path, paper_id: str, rel: str, cfg: Config, *, is_main: bool):
    from sei.ingest.pdf import PdfResult

    payload = run_isolated(_parse_pdf_json, (str(path), paper_id, rel, cfg.model_dump_json(), is_main),
                           timeout=cfg.ingest.pdf_timeout_seconds, memory_mb=cfg.ingest.pdf_memory_mb)
    return PdfResult.model_validate_json(payload)

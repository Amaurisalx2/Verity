"""Persisted investigation events (spec 9.6). One JSON object per line in `runs/<id>/events.jsonl`, appended by the
pipeline and tailed by the API. Each event carries a run-wide sequence number `seq`, so a client that reconnects can
resume after the last event it saw, and a page refresh replays the same history. A sink with no file is a no-op, so
stage code never depends on it."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path


_FILE_LOCKS: dict[str, threading.Lock] = {}
_FILE_SEQ: dict[str, int] = {}


def _file_lock(key: str) -> threading.Lock:
    return _FILE_LOCKS.setdefault(key, threading.Lock())


class EventSink:
    def __init__(self, path: Path | None = None, investigation_id: str | None = None):
        self.path = path
        self.investigation_id = investigation_id
        self._key = str(path.resolve()) if path is not None else ""
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            with _file_lock(self._key):
                _FILE_SEQ.setdefault(self._key, sum(
                    1 for line in (path.read_text(encoding="utf-8").splitlines() if path.is_file() else []) if line.strip()))

    def emit(self, type_: str, **data) -> None:
        if self.path is None:
            return
        with _file_lock(self._key):
            _FILE_SEQ[self._key] += 1
            event = {"seq": _FILE_SEQ[self._key], "type": type_, "ts": round(time.time(), 3)}
            if self.investigation_id:
                event["investigation_id"] = self.investigation_id
            line = json.dumps({**event, **data}, ensure_ascii=False, default=str)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")

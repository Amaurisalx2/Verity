"""Persisted investigation events (spec 9.6). One JSON object per line in `runs/<id>/events.jsonl`, appended by the
pipeline and tailed by the API. Each event carries a run-wide sequence number `seq`, so a client that reconnects can
resume after the last event it saw, and a page refresh replays the same history. A sink with no file is a no-op, so
stage code never depends on it."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path


class EventSink:
    def __init__(self, path: Path | None = None, investigation_id: str | None = None):
        self.path = path
        self.investigation_id = investigation_id
        self._lock = threading.Lock()
        self._seq = 0
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.is_file():
                self._seq = sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())

    def emit(self, type_: str, **data) -> None:
        if self.path is None:
            return
        with self._lock:
            self._seq += 1
            event = {"seq": self._seq, "type": type_, "ts": round(time.time(), 3)}
            if self.investigation_id:
                event["investigation_id"] = self.investigation_id
            line = json.dumps({**event, **data}, ensure_ascii=False, default=str)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")

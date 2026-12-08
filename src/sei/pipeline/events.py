"""Progress events for live views (plan 11.1 `/events`). One JSON object per line in `runs/<id>/events.jsonl`,
appended by the pipeline and tailed by the API. A sink with no file is a no-op, so stage code never depends on it."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path


class EventSink:
    def __init__(self, path: Path | None = None):
        self.path = path
        self._lock = threading.Lock()
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, type_: str, **data) -> None:
        if self.path is None:
            return
        line = json.dumps({"type": type_, "ts": round(time.time(), 3), **data}, ensure_ascii=False, default=str)
        with self._lock, self.path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")


class StageLog(list):
    """The per-paper stage log; every timed entry is also published as a `stage_finished` event."""

    def __init__(self, sink: EventSink | None = None, paper_id: str | None = None):
        super().__init__()
        self.sink, self.paper_id = sink, paper_id

    def append(self, entry: dict) -> None:  # type: ignore[override]
        super().append(entry)
        if self.sink is not None and "seconds" in entry and entry.get("stage") != "analysis":
            self.sink.emit("stage_finished", paper_id=self.paper_id, **entry)

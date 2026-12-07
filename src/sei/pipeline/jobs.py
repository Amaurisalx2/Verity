"""JobRunner interface and the default in-process pool (plan 11.2).

Stage code must not import any backend; only the orchestrator does. A Celery backend can
implement the same interface later without touching stage code.
"""

from __future__ import annotations

import itertools
import threading
from abc import ABC, abstractmethod
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable, Literal

JobStatus = Literal["pending", "running", "done", "failed", "cancelled"]


class JobRunner(ABC):
    @abstractmethod
    def submit(self, task: Callable[..., Any], *args: Any) -> str: ...

    @abstractmethod
    def status(self, job_id: str) -> JobStatus: ...

    @abstractmethod
    def cancel(self, job_id: str) -> bool: ...

    @abstractmethod
    def result(self, job_id: str) -> Any:
        """Block until the job finishes; re-raise the task's exception if it failed."""


class InProcessJobRunner(JobRunner):
    def __init__(self, max_workers: int = 4):
        self._pool = ThreadPoolExecutor(max_workers=max(1, max_workers))
        self._jobs: dict[str, Future] = {}
        self._running: set[str] = set()
        self._lock = threading.Lock()
        self._ids = itertools.count(1)

    def submit(self, task: Callable[..., Any], *args: Any) -> str:
        job_id = f"job-{next(self._ids)}"

        def wrapped() -> Any:
            with self._lock:
                self._running.add(job_id)
            try:
                return task(*args)
            finally:
                with self._lock:
                    self._running.discard(job_id)

        self._jobs[job_id] = self._pool.submit(wrapped)
        return job_id

    def status(self, job_id: str) -> JobStatus:
        fut = self._jobs[job_id]
        if fut.cancelled():
            return "cancelled"
        if fut.done():
            return "failed" if fut.exception() is not None else "done"
        with self._lock:
            return "running" if job_id in self._running else "pending"

    def cancel(self, job_id: str) -> bool:
        return self._jobs[job_id].cancel()

    def result(self, job_id: str) -> Any:
        return self._jobs[job_id].result()

    def shutdown(self) -> None:
        self._pool.shutdown(wait=True)

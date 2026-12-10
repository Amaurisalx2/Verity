"""Per-paper task graph executor (spec 7.1 'task graph', 7.9 collaboration rules).

Tasks run on a small thread pool as soon as their dependencies have finished. A task listed in `requires` must have
completed (fully or partly) or it is marked `blocked` without running; a task listed only in `after` waits for
the other to finish but runs whatever its outcome. A task that raises is marked `failed`: the run continues.
Every state change is persisted to `tasks.json` and published as an event, so what a viewer shows is what happened."""

from __future__ import annotations

import json
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from sei.models.orchestration import AGENTS, AgentTask, Phase, TaskStatus
from sei.pipeline.events import EventSink

PHASES: tuple[Phase, ...] = ("investigation", "verification", "dossier")
_DONE_OK = {"completed", "partial"}
_FINAL = {"completed", "partial", "failed", "blocked", "not_applicable", "needs_review"}


@dataclass
class TaskResult:
    status: TaskStatus = "completed"
    outputs: dict[str, Any] = field(default_factory=dict)
    checks_run: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    reason: str | None = None


@dataclass
class TaskSpec:
    key: str
    agent: str
    stage: str
    phase: Phase
    title: str
    fn: Callable[[AgentTask], TaskResult]
    requires: tuple[str, ...] = ()
    after: tuple[str, ...] = ()
    inputs: tuple[str, ...] = ()
    gate: Callable[[], TaskResult | None] | None = None  # a decision not to run, taken before the task starts


def _cyclic_keys(by_key: dict[str, TaskSpec]) -> set[str]:
    """Keys left after Kahn's algorithm: exactly the tasks on or behind a dependency cycle."""
    indeg = {k: 0 for k in by_key}
    edges: dict[str, list[str]] = {k: [] for k in by_key}
    for key, spec in by_key.items():
        for dep in spec.requires + spec.after:
            if dep in by_key:
                edges[dep].append(key)
                indeg[key] += 1
    queue = [k for k, n in indeg.items() if n == 0]
    while queue:
        key = queue.pop()
        for nxt in edges[key]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    remaining = {k for k, n in indeg.items() if n > 0}
    if not remaining:
        return set()
    cyc: set[str] = set()
    for start in remaining:
        stack = [n for n in edges[start] if n in remaining]
        seen: set[str] = set()
        while stack:
            n = stack.pop()
            if n == start:
                cyc.add(start)
                break
            if n in seen:
                continue
            seen.add(n)
            stack.extend(m for m in edges[n] if m in remaining)
    return cyc


class PaperScheduler:
    def __init__(self, paper_id: str, sink: EventSink, tasks_path: Path | None = None, max_workers: int = 4):
        self.paper_id, self.sink, self.tasks_path, self.max_workers = paper_id, sink, tasks_path, max_workers
        self.tasks: dict[str, AgentTask] = {}
        self._lock = threading.Lock()
        self._phase_started: set[str] = set()

    # -- persistence and events ---------------------------------------------------------------------------------

    def _persist(self) -> None:
        if self.tasks_path is None:
            return
        self.tasks_path.parent.mkdir(parents=True, exist_ok=True)
        data = [t.model_dump(mode="json") for t in self.tasks.values()]
        self.tasks_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def _phase_event(self, phase: str, kind: str) -> None:
        self.sink.emit(f"phase.{phase}.{kind}", paper_id=self.paper_id, phase=phase)

    def _event(self, type_: str, t: AgentTask, **extra) -> None:
        self.sink.emit(type_, paper_id=self.paper_id, task_id=t.task_id, agent=t.agent, key=t.key, stage=t.stage,
                       phase=t.phase, title=t.title, status=t.status, **extra)

    # -- execution ----------------------------------------------------------------------------------------------

    def _start(self, t: AgentTask) -> None:
        with self._lock:
            t.status, t.started_at = "working", time.time()
            first = t.phase not in self._phase_started
            self._phase_started.add(t.phase)
            self._persist()
        if first:
            self._phase_event(t.phase, "started")
        self._event("agent.started", t)

    def _finish(self, t: AgentTask, r: TaskResult) -> None:
        with self._lock:
            now = time.time()
            t.status, t.outputs, t.checks_run = r.status, r.outputs, r.checks_run
            t.limitations, t.errors, t.reason = r.limitations, r.errors, r.reason
            if t.started_at is not None:
                t.finished_at, t.seconds = now, round(now - t.started_at, 3)
            self._persist()
        kind = "agent.failed" if r.status == "failed" else (
            "agent.completed" if r.status in _DONE_OK else "agent.skipped")
        self._event(kind, t, outputs=t.outputs, reason=t.reason, errors=t.errors, seconds=t.seconds)
        with self._lock:
            phase_done = all(x.status in _FINAL for x in self.tasks.values() if x.phase == t.phase)
            never_started = t.phase not in self._phase_started
            if phase_done:
                self._phase_started.add(t.phase)
        if phase_done:
            if never_started:
                self._phase_event(t.phase, "started")
            self._phase_event(t.phase, "completed")

    def _run_one(self, spec: TaskSpec) -> None:
        t = self.tasks[f"{self.paper_id}:{spec.key}"]
        blockers = [self.tasks[f"{self.paper_id}:{k}"] for k in spec.requires
                    if self.tasks[f"{self.paper_id}:{k}"].status not in _DONE_OK]
        if blockers:
            b = blockers[0]
            self._finish(t, TaskResult("blocked", reason=f"required task did not complete: {b.title} ({b.status})"))
            return
        if spec.gate is not None and (decision := spec.gate()) is not None:
            self._finish(t, decision)
            return
        self._start(t)
        try:
            result = spec.fn(t)
        except Exception as exc:  # noqa: BLE001 - invariant 10: a failed task never aborts the paper
            result = TaskResult("failed", errors=[f"{type(exc).__name__}: {exc}"[:400]],
                                reason="the task raised an error")
        self._finish(t, result)

    def run(self, specs: list[TaskSpec]) -> dict[str, AgentTask]:
        by_key = {s.key: s for s in specs}
        for s in specs:
            self.tasks[f"{self.paper_id}:{s.key}"] = AgentTask(
                task_id=f"{self.paper_id}:{s.key}", paper_id=self.paper_id, agent=s.agent, key=s.key, stage=s.stage,
                phase=s.phase, title=s.title, inputs=list(s.inputs),
                depends_on=[f"{self.paper_id}:{k}" for k in dict.fromkeys(s.requires + s.after)])
        unknown = {s.key: [d for d in s.requires + s.after if d not in by_key] for s in specs}
        unknown = {k: v for k, v in unknown.items() if v}
        for key, deps in unknown.items():
            t = self.tasks[f"{self.paper_id}:{key}"]
            t.status, t.reason = "blocked", f"unknown dependency: {', '.join(deps)}"
        cyclic = _cyclic_keys(by_key)
        for key in sorted(cyclic):
            t = self.tasks[f"{self.paper_id}:{key}"]
            t.status, t.reason = "blocked", "dependency cycle in the task graph"
        self._persist()
        pending = {s.key for s in specs if s.key not in unknown and s.key not in cyclic}
        running: dict[Any, str] = {}
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            while pending or running:
                for key in sorted(pending):
                    deps = by_key[key].requires + by_key[key].after
                    if all(self.tasks[f"{self.paper_id}:{d}"].status in _FINAL for d in deps):
                        pending.discard(key)
                        running[pool.submit(self._run_one, by_key[key])] = key
                if running:
                    done, _ = wait(running, return_when=FIRST_COMPLETED)
                    for f in done:
                        running.pop(f)
                        f.result()
        return self.tasks


def agent_label(agent: str) -> str:
    return AGENTS[agent]["name"]

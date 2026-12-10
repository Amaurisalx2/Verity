"""The agent runtime: a tool-using loop on top of the structured model client.

An agent is a model that, at each step, chooses an action (search, read, look at the deterministic checks, or finish), sees what
the tool returned, and goes on until it finishes or runs out of steps. The tools are plain code over the paper's source index, so
whatever an agent reads is real and whatever it cites can be validated afterwards. Every step is reported (so the screen shows the
fleet at work) and kept in the trace.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, TypeVar

from pydantic import BaseModel

from sei.ingest.index import BM25Index
from sei.llm.client import LLMClient, LLMRequest
from sei.llm.prompts.common import render_units
from sei.models import CheckResult, SourceIndex, SourceUnit

S = TypeVar("S", bound=BaseModel)
OBSERVATION_CHARS = 1800


class Reporter:
    """Announces agents and what they do. With no sink it does nothing, so agent code never depends on it."""

    def __init__(self, sink=None, paper_id: str | None = None):
        self.sink, self.paper_id = sink, paper_id

    def _emit(self, type_: str, **data) -> None:
        if self.sink is not None:
            self.sink.emit(type_, paper_id=self.paper_id, **data)

    def spawned(self, agent: str, instance: str, task: str) -> None:
        self._emit("agent.spawned", agent=agent, instance=instance, task=task)

    def step(self, agent: str, instance: str, n: int, action: str, detail: str) -> None:
        self._emit("agent.step", agent=agent, instance=instance, step=n, action=action, detail=detail)

    def finished(self, agent: str, instance: str, outcome: str, summary: str, steps: int) -> None:
        self._emit("agent.finished", agent=agent, instance=instance, outcome=outcome, summary=summary, steps=steps)

    def revised(self, reason: str, action: str) -> None:
        self._emit("plan.revised", reason=reason, action=action)


@dataclass
class Workspace:
    """What an agent can look at: the paper's units and the checks code already ran. `seen` is every unit id the agent has been
    shown; anything it cites must be one of them."""

    index: SourceIndex
    bm25: BM25Index
    checks: Callable[[], list[CheckResult]] = lambda: []
    seen: set[str] = field(default_factory=set)

    def show(self, units: list[SourceUnit]) -> None:
        self.seen.update(u.unit_id for u in units)

    def resolve(self, ref: str | None) -> SourceUnit | None:
        return self.index.get_unit(ref) if ref else None

    def search(self, query: str | None, kinds: set[str] | None = None, k: int = 6) -> str:
        if not query or not query.strip():
            return "Give a query to search for."
        hits = [self.index.get_unit(i) for i, _ in self.bm25.search(query, k=k, kinds=kinds)]
        units = [u for u in hits if u is not None]
        self.show(units)
        if not units:
            return "No unit matches that query. Try other words from the claim or from the method."
        return "\n".join(f"{u.unit_id} ({u.kind}): {' '.join(u.text.split())[:170]}" for u in units)

    def read(self, ref: str | None) -> str:
        u = self.resolve(ref)
        if u is None:
            return f"There is no unit {ref!r}. Use an id from the candidates or from a search result."
        self.show([u])
        text = render_units([u])
        return text if len(text) <= OBSERVATION_CHARS else text[:OBSERVATION_CHARS] + "\n[truncated]"

    def related_checks(self, related: Callable[[CheckResult], bool], limit: int = 8) -> str:
        rows = [c for c in self.checks() if c.outcome in ("pass", "fail") and related(c)]
        if not rows:
            return "No deterministic check (recomputation, arithmetic, code run) bears on this."
        return "\n".join(f"{c.check_id} {c.check_type}: {c.outcome}. {' '.join(c.reason.split())[:220]}" for c in rows[:limit])


def run_agent(llm: LLMClient, request: LLMRequest, schema: type[S], tools: dict[str, Callable[[S], str]], *, max_steps: int,
              on_step: Callable[[int, S], None] | None = None, agent: str | None = None,
              instance: str | None = None) -> tuple[S, list[dict]]:
    """Run the loop. Returns the final step and the trace. The last allowed step must be a finish; a tool request on it is
    taken as finishing with whatever the step already holds. LLMError subclasses propagate to the caller."""
    scratch = ""
    trace: list[dict] = []
    for n in range(1, max_steps + 1):
        last = n == max_steps
        note = "\n\nThis is your last step: answer now with action \"finish\"." if last else ""
        trace_fields = {"user": request.user + scratch + note}
        if agent:
            trace_fields["agent"] = agent
        if instance:
            trace_fields["instance"] = instance
        step = llm.complete(request.model_copy(update=trace_fields), schema)
        action = getattr(step, "action", "finish")
        arg = getattr(step, "query", None) or getattr(step, "unit_id", None) or ""
        trace.append({"n": n, "action": action, "arg": arg, "thought": getattr(step, "thought", "")[:240]})
        if on_step is not None:
            on_step(n, step)
        if action == "finish" or last:
            return step, trace
        tool = tools.get(action)
        obs = tool(step) if tool else f"Unknown action {action!r}. Choose one of: {', '.join(sorted(tools))}, finish."
        scratch += (f"\n\n[Step {n}] {getattr(step, 'thought', '').strip()}\nAction: {action}"
                    + (f" {arg}" if arg else "") + f"\nResult:\n{obs}")
    raise AssertionError("unreachable")

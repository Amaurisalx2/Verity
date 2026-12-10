from sei.pipeline.events import EventSink
from sei.pipeline.scheduler import PaperScheduler, TaskResult, TaskSpec


def test_a_dependency_cycle_is_blocked_instead_of_hanging():
    specs = [
        TaskSpec("a", "research", "S3", "verification", "A", lambda t: TaskResult(), requires=("b",)),
        TaskSpec("b", "research", "S3", "verification", "B", lambda t: TaskResult(), requires=("a",)),
    ]
    tasks = PaperScheduler("P01", EventSink()).run(specs)
    assert all(t.status == "blocked" and "cycle" in (t.reason or "") for t in tasks.values())

from sei.pipeline.events import EventSink
from sei.pipeline.scheduler import PaperScheduler, TaskResult, TaskSpec


def test_a_dependency_cycle_is_blocked_instead_of_hanging():
    specs = [
        TaskSpec("a", "research", "S3", "verification", "A", lambda t: TaskResult(), requires=("b",)),
        TaskSpec("b", "research", "S3", "verification", "B", lambda t: TaskResult(), requires=("a",)),
    ]
    tasks = PaperScheduler("P01", EventSink()).run(specs)
    assert all(t.status == "blocked" and "cycle" in (t.reason or "") for t in tasks.values())


def test_only_cycle_members_are_blocked_and_unrelated_tasks_run():
    ran = []
    specs = [
        TaskSpec("a", "research", "S3", "verification", "A", lambda t: (ran.append("a") or TaskResult()), requires=("b",)),
        TaskSpec("b", "research", "S3", "verification", "B", lambda t: (ran.append("b") or TaskResult()), requires=("a",)),
        TaskSpec("c", "research", "S3", "verification", "C", lambda t: (ran.append("c") or TaskResult())),
    ]
    tasks = PaperScheduler("P01", EventSink()).run(specs)
    assert ran == ["c"]
    assert tasks["P01:a"].status == tasks["P01:b"].status == "blocked"
    assert tasks["P01:c"].status == "completed"


def test_a_missing_dependency_blocks_without_raising():
    specs = [TaskSpec("a", "research", "S3", "verification", "A", lambda t: TaskResult(), requires=("nope",))]
    tasks = PaperScheduler("P01", EventSink()).run(specs)
    assert tasks["P01:a"].status == "blocked" and "unknown dependency" in tasks["P01:a"].reason

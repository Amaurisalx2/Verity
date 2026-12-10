from sei.pipeline.events import EventSink


def test_two_sinks_on_the_same_file_never_duplicate_a_sequence(tmp_path):
    path = tmp_path / "events.jsonl"
    a = EventSink(path, "r")
    b = EventSink(path, "r")
    a.emit("one")
    b.emit("two")
    b.emit("three")
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line]
    seqs = [__import__("json").loads(line)["seq"] for line in lines]
    assert seqs == [1, 2, 3]

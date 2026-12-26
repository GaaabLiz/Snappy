import pytest

from snappy.model.script_management import execution_output
from snappy.model.script_management.execution_file_action import FileActionCancelled
from snappy.model.script_management.execution_output import FileBackedText


def test_linked_command_output_is_decoded_from_log_in_bounded_chunks(tmp_path, monkeypatch):
    path = tmp_path / "stdout.log"
    expected = "a" * (1024 * 1024 - 1) + "🌿" + "record:🌿" * 250_000
    encoded = expected.encode("utf-8")
    path.write_bytes(encoded)

    output = FileBackedText(path, "utf-8")
    read_log_chunk = execution_output.read_log_chunk
    reads = []

    def observe_read(path, offset, limit):
        reads.append((offset, limit))
        return read_log_chunk(path, offset, limit)

    monkeypatch.setattr(execution_output, "read_log_chunk", observe_read)

    assert output.path == path
    assert set(output.__dict__) == {"path", "encoding"}
    assert reads == []
    assert str(output) == expected
    assert [offset for offset, _ in reads] == [
        *range(0, len(encoded), 1024 * 1024),
        len(encoded),
    ]
    assert all(limit == 1024 * 1024 for _, limit in reads)


def test_file_backed_text_checks_stop_between_log_chunks(tmp_path, monkeypatch):
    path = tmp_path / "stdout.log"
    path.write_bytes(b"x" * (3 * 1024 * 1024))
    output = FileBackedText(path, "utf-8")
    read_log_chunk = execution_output.read_log_chunk
    reads = []

    def observe_read(path, offset, limit):
        reads.append(offset)
        return read_log_chunk(path, offset, limit)

    checks = 0

    def stop_after_two_chunks():
        nonlocal checks
        checks += 1
        if checks == 4:
            raise FileActionCancelled("Script action cancelled")

    monkeypatch.setattr(execution_output, "read_log_chunk", observe_read)

    with pytest.raises(FileActionCancelled):
        output.read(stop_after_two_chunks)

    assert reads == [0, 1024 * 1024]
    assert checks == 4


def test_linked_command_output_rejects_data_over_the_materialization_limit(tmp_path, monkeypatch):
    path = tmp_path / "stdout.log"
    path.write_bytes(b"x" * (execution_output.MAX_LINKED_OUTPUT_BYTES + 1))
    output = FileBackedText(path, "utf-8")
    reads = []
    monkeypatch.setattr(
        execution_output,
        "read_log_chunk",
        lambda *args: reads.append(args) or b"unexpected",
    )

    with pytest.raises(ValueError, match="8 MiB in-memory limit"):
        output.read()

    assert reads == []

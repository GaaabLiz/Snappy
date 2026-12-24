from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from snappy.domain import script_definitions as d
from snappy.model.script_management import execution_zip
from snappy.model.script_management.execution_file_action import FileActionCancelled
from snappy.model.script_management.execution_history import ExecutionHistory
from snappy.model.script_management.execution_service import ExecutionService
from snappy.model.script_management.execution_snapshot import PreparedExecution
from snappy.model.script_management.serialization import deserialize_resource, serialize_resource


def _write_zip(path, entries):
    with ZipFile(path, "w") as archive:
        for name, value in entries.items():
            archive.writestr(name, value)


def _paths(tmp_path):
    archive = tmp_path / "source.zip"
    destination = tmp_path / "destination"
    destination.mkdir()
    locks = tmp_path / "locks"
    locks.mkdir()
    return archive, destination, locks


@pytest.mark.parametrize("collision", [False, True])
def test_custom_zip_destination_preserves_unrelated_entries(tmp_path, collision):
    archive, destination, locks = _paths(tmp_path)
    _write_zip(archive, {"new.txt": "new", "shared/sub.txt": "updated"})
    (destination / "keep.txt").write_text("keep")
    if collision:
        (destination / "shared").mkdir()
        (destination / "shared" / "old.txt").write_text("old")
    action = d.ExtractZip(
        "zip",
        "Unzip",
        archive=str(archive),
        destination=d.ZipDestination.CUSTOM,
        custom_directory=str(destination),
    )
    task = SimpleNamespace(is_cancelled=False)
    if collision:
        with pytest.raises(ValueError, match="shared already exists"):
            execution_zip.run_zip_extraction(action, tmp_path, task, protected=(), locks=locks)
        assert not (destination / "new.txt").exists()
        assert (destination / "shared" / "old.txt").read_text() == "old"
        action = replace(action, replace_contents=True)
    result = execution_zip.run_zip_extraction(action, tmp_path, task, protected=(), locks=locks)
    assert result.directory == destination
    assert (destination / "new.txt").read_text() == "new"
    assert (destination / "shared" / "sub.txt").read_text() == "updated"
    assert not (destination / "shared" / "old.txt").exists()
    assert (destination / "keep.txt").read_text() == "keep"
    if collision:
        assert result.recovery_path is not None
        assert (result.recovery_path / "shared" / "old.txt").read_text() == "old"
        assert {item.name for item in destination.iterdir()} == {
            "new.txt",
            "shared",
            "keep.txt",
            result.recovery_path.parent.name,
        }
    else:
        assert result.recovery_path is None
        assert {item.name for item in destination.iterdir()} == {"new.txt", "shared", "keep.txt"}


def test_zip_rolls_back_if_publication_fails(tmp_path, monkeypatch):
    archive, destination, locks = _paths(tmp_path)
    _write_zip(archive, {"one": "new one", "two": "new two"})
    (destination / "one").write_text("old one")
    (destination / "two").write_text("old two")
    original_move = execution_zip.rename_and_sync

    def fail_last_move(source, target, **kwargs):
        if source.parent.name == "extracted" and source.name == "two":
            raise OSError("disk error")
        original_move(source, target, **kwargs)

    monkeypatch.setattr(execution_zip, "rename_and_sync", fail_last_move)
    action = d.ExtractZip("zip", "Unzip", archive=str(archive), replace_contents=True)
    with pytest.raises(OSError, match="disk error"):
        execution_zip.run_zip_extraction(
            action,
            destination,
            SimpleNamespace(is_cancelled=False),
            protected=(),
            locks=locks,
        )
    assert (destination / "one").read_text() == "old one"
    assert (destination / "two").read_text() == "old two"


def test_stop_during_zip_member_copy_removes_stage_without_publication(tmp_path, monkeypatch):
    archive, destination, locks = _paths(tmp_path)
    _write_zip(archive, {"large.bin": "x" * (3 * 1024 * 1024)})
    action = d.ExtractZip(
        "zip",
        "Unzip",
        archive=str(archive),
        destination=d.ZipDestination.CUSTOM,
        custom_directory=str(destination),
    )
    task = SimpleNamespace(is_cancelled=False)
    original_extract = execution_zip.extract_zip

    def cancel_during_copy(zip_path, extraction_directory, **kwargs):
        is_cancelled = kwargs["is_cancelled"]
        checks = 0

        def cancel_after_member_chunks():
            nonlocal checks
            checks += 1
            task.is_cancelled = checks >= 5
            return is_cancelled()

        kwargs["is_cancelled"] = cancel_after_member_chunks
        return original_extract(zip_path, extraction_directory, **kwargs)

    monkeypatch.setattr(execution_zip, "extract_zip", cancel_during_copy)
    with pytest.raises(FileActionCancelled, match="cancelled"):
        execution_zip.run_zip_extraction(action, tmp_path, task, protected=(), locks=locks)

    assert not list(destination.iterdir())
    assert not list(destination.glob(".snappy-zip-*"))


def test_rejects_protected_run_marker(tmp_path):
    archive, destination, locks = _paths(tmp_path)
    _write_zip(archive, {".snappy-execution": "other"})
    (destination / ".snappy-execution").write_text("original")
    action = d.ExtractZip("zip", "Unzip", archive=str(archive), replace_contents=True)
    with pytest.raises(ValueError, match="protected path"):
        execution_zip.run_zip_extraction(
            action,
            destination,
            SimpleNamespace(is_cancelled=False),
            protected=(),
            locks=locks,
        )
    assert (destination / ".snappy-execution").read_text() == "original"


def test_linked_zip_extracts_to_script_working_directory(qtbot, tmp_path):
    archive, root, _ = _paths(tmp_path)
    _write_zip(archive, {"document.txt": "text"})
    now = datetime.now(UTC)
    source = d.InputNode("source", "Archive", value_type=d.NodeValueType.PATH)
    unzip = d.ExtractZip("unzip", "Unzip")
    script = d.Script(
        "job",
        "Job",
        "",
        now,
        now,
        (d.ManualTrigger("go", "Go"), source, unzip),
        data_links=(d.DataLink(source.id, unzip.id),),
        field_bindings=(
            d.FieldBinding(unzip.id, "archive", (d.OutputReference(source.id, "value"),)),
        ),
    )
    assert deserialize_resource(serialize_resource(script)) == script
    service = ExecutionService(ExecutionHistory(tmp_path / "history.sqlite"), root)
    service.input_requested.connect(
        lambda identity, node: service.respond_to_input(identity, node.id, str(archive))
    )
    results = []
    service.finished.connect(lambda _, execution: results.append(execution))
    run_id = "a" * 32
    execution = d.Execution(
        run_id,
        script,
        "go",
        now,
        results=tuple(
            d.ActionResult(node.id, node.name, d.ActionStatus.WAITING) for node in (source, unzip)
        ),
    )
    service.start(PreparedExecution(execution, (), ()))
    qtbot.waitUntil(lambda: bool(results))
    assert results[0].status is d.ExecutionStatus.SUCCEEDED
    assert (root / run_id / "document.txt").read_text() == "text"

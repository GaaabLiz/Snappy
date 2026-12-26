from datetime import UTC, datetime
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from snappy.domain import script_definitions as d
from snappy.model.script_management import execution_local_copy
from snappy.model.script_management.execution_history import ExecutionHistory
from snappy.model.script_management.execution_service import ExecutionService
from snappy.model.script_management.execution_snapshot import PreparedExecution
from snappy.model.script_management.serialization import deserialize_resource, serialize_resource


@pytest.mark.parametrize("existing", [False, True])
def test_zip_output_drives_replacement_after_local_backup(qtbot, tmp_path, existing):
    archive = tmp_path / "source.zip"
    with ZipFile(archive, "w") as zipped:
        zipped.writestr("content/config/current.ini", "updated")
        zipped.writestr("content/config/empty/", "")
        zipped.writestr("content/unrelated/readme", "unrelated")
    backups = tmp_path / "backups"
    backups.mkdir()
    target = tmp_path / "config"
    if existing:
        target.mkdir()
        (target / "obsolete.ini").write_text("original")
        (target / "empty-old").mkdir()
    (tmp_path / "keep").write_text("keep")

    unzip = d.ExtractZip("unzip", "Unzip", archive=str(archive))
    backup = d.CreateBackup(
        "backup",
        "Backup",
        source=d.TargetSource.LOCAL_FOLDER,
        local_folder=str(target),
        backup_directory=str(backups),
    )
    copy = d.ReplaceLocalEntry(
        "copy", "Replace configuration", relative_path="content/config", destination=str(target)
    )
    now = datetime.now(UTC)
    script = d.Script(
        "job",
        "Job",
        "",
        now,
        now,
        (d.ManualTrigger("go", "Go"), unzip, backup, copy),
        stop_on_error=True,
        data_links=(d.DataLink(unzip.id, copy.id),),
        field_bindings=(
            d.FieldBinding(
                copy.id, "source_directory", (d.OutputReference(unzip.id, "directory"),)
            ),
        ),
    )
    assert deserialize_resource(serialize_resource(script)) == script
    run_root = tmp_path / "runs"
    run_root.mkdir()
    service = ExecutionService(ExecutionHistory(tmp_path / "history.sqlite"), run_root)
    results = []
    service.finished.connect(lambda _, execution: results.append(execution))
    execution = d.Execution(
        "a" * 32,
        script,
        "go",
        now,
        results=tuple(
            d.ActionResult(node.id, node.name, d.ActionStatus.WAITING)
            for node in (unzip, backup, copy)
        ),
    )
    service.start(PreparedExecution(execution, (), ()))
    qtbot.waitUntil(lambda: bool(results))
    assert results[0].status is d.ExecutionStatus.SUCCEEDED, results[0].results
    assert {item.name for item in target.iterdir()} == {"current.ini", "empty"}
    assert (target / "current.ini").read_text() == "updated"
    assert (target / "empty").is_dir()
    assert not (tmp_path / "unrelated").exists()
    assert (tmp_path / "keep").read_text() == "keep"
    assert (run_root / execution.id / "content/config/current.ini").read_text() == "updated"
    archives = list(backups.glob("*.zip"))
    if existing:
        assert len(archives) == 1
        with ZipFile(archives[0]) as zipped:
            assert zipped.read("config/obsolete.ini") == b"original"
            assert "config/empty-old/" in zipped.namelist()
    else:
        assert archives == []
        assert "folder does not exist" in results[0].results[1].detail


@pytest.mark.parametrize("after_rename", [False, True])
def test_replacement_restores_old_entry_if_publication_fails(tmp_path, monkeypatch, after_rename):
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    (source_dir / "config").write_text("new")
    target = tmp_path / "config"
    target.write_text("original")
    locks = tmp_path / "locks"
    locks.mkdir()
    rename = execution_local_copy.rename_and_sync

    def fail(source, destination, **kwargs):
        if source.name != "replacement":
            return rename(source, destination, **kwargs)
        if after_rename:
            rename(source, destination, **kwargs)
        raise OSError("publication failed")

    monkeypatch.setattr(execution_local_copy, "rename_and_sync", fail)
    action = d.ReplaceLocalEntry(
        "copy",
        "Copy",
        source_directory=str(source_dir),
        relative_path="config",
        destination=str(target),
    )
    with pytest.raises(OSError, match="publication failed"):
        execution_local_copy.run_local_replacement(
            action, SimpleNamespace(is_cancelled=False), protected=(), locks=locks
        )
    assert target.read_text() == "original"
    assert (source_dir / "config").read_text() == "new"


def test_replacement_rejects_a_source_tree_changed_during_copy(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source_tree = source / "tree"
    source_tree.mkdir(parents=True)
    (source_tree / "a").write_text("v1")
    (source_tree / "b").write_text("v1")
    destination = tmp_path / "destination"
    target = destination / "tree"
    target.mkdir(parents=True)
    (target / "keep").write_text("original")
    locks = tmp_path / "locks"
    locks.mkdir()

    copy2 = execution_local_copy.shutil.copy2
    changed = False

    def mutate_source_after_first_file(path, output, **kwargs):
        nonlocal changed
        result = copy2(path, output, **kwargs)
        if not changed:
            changed = True
            (source_tree / "a").write_text("v2")
            (source_tree / "b").write_text("v2")
        return result

    monkeypatch.setattr(execution_local_copy.shutil, "copy2", mutate_source_after_first_file)
    action = d.ReplaceLocalEntry(
        "copy",
        "Copy",
        source_directory=str(source),
        relative_path="tree",
        destination=str(target),
    )

    with pytest.raises(ValueError, match="source changed while copying"):
        execution_local_copy.run_local_replacement(
            action, SimpleNamespace(is_cancelled=False), protected=(), locks=locks
        )

    assert changed
    assert (target / "keep").read_text() == "original"
    assert {path.name for path in target.iterdir()} == {"keep"}
    assert (source_tree / "a").read_text() == "v2"
    assert (source_tree / "b").read_text() == "v2"
    assert not list(destination.glob(".snappy-copy-*"))
    assert not list(locks.glob("tree-publication-*.json"))


def test_replacement_rejects_traversal_and_protected_destinations(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "config").mkdir()
    target = tmp_path / "target"
    target.mkdir()
    (target / "keep").touch()
    lock_root = tmp_path / "locks"
    lock_root.mkdir()
    task = SimpleNamespace(is_cancelled=False)
    for relative, message in ((r"..\target", "relative path"), ("config", "protected")):
        action = d.ReplaceLocalEntry(
            "copy",
            "Copy",
            source_directory=str(source),
            relative_path=relative,
            destination=str(target),
        )
        with pytest.raises(ValueError, match=message):
            execution_local_copy.run_local_replacement(
                action, task, protected=(target / "keep",), locks=lock_root
            )
    assert (target / "keep").is_file()

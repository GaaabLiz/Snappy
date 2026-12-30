import shutil
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile

import pytest

from snappy.core.scripts import domain as d
from snappy.core.scripts.actions import local_copy as execution_local_copy
from snappy.core.scripts.execution.preparation import PreparedExecution
from snappy.core.scripts.history.store import ExecutionHistory
from snappy.core.scripts.recovery import tree_cleanup as execution_tree_cleanup
from snappy.core.scripts.recovery import tree_versions as execution_tree_versions
from snappy.core.scripts.recovery.tree_versions import (
    RetainedTreeSizeCancelled,
    delete_retained_tree_version,
    measure_retained_tree_version_size,
    remove_retained_tree_version_reference,
    retained_tree_versions,
)
from snappy.core.scripts.serialization import deserialize_resource, serialize_resource
from snappy.core.snap import SnapshotCatalogue, SnapshotSettings
from snappy.model.catalogue.commands import sync_snapshot
from snappy.model.scripts.execution import ExecutionService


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

    copy_file = execution_local_copy._copy_regular_file
    changed = False

    def mutate_source_after_first_file(path, output, check_stop):
        nonlocal changed
        result = copy_file(path, output, check_stop)
        if not changed:
            changed = True
            (source_tree / "a").write_text("v2")
            (source_tree / "b").write_text("v2")
        return result

    monkeypatch.setattr(execution_local_copy, "_copy_regular_file", mutate_source_after_first_file)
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


def test_replacement_stop_during_large_file_copy_keeps_old_target(tmp_path, monkeypatch):
    from snappy.core.scripts.actions.files import FileActionCancelled

    source_dir = tmp_path / "source"
    source_dir.mkdir()
    (source_dir / "config").write_bytes(b"new" * (1024 * 1024))
    target = tmp_path / "config"
    target.write_text("original", encoding="utf-8")
    locks = tmp_path / "locks"
    locks.mkdir()

    copy_file = execution_local_copy._copy_regular_file
    checks = 0

    def stop_after_chunk(source, output, check_stop):
        nonlocal checks

        def cancel_after_first_chunk():
            nonlocal checks
            checks += 1
            if checks == 3:
                raise FileActionCancelled("Local file action cancelled before publication")
            check_stop()

        return copy_file(source, output, cancel_after_first_chunk)

    monkeypatch.setattr(execution_local_copy, "_copy_regular_file", stop_after_chunk)
    action = d.ReplaceLocalEntry(
        "copy",
        "Copy",
        source_directory=str(source_dir),
        relative_path="config",
        destination=str(target),
    )

    with pytest.raises(FileActionCancelled):
        execution_local_copy.run_local_replacement(
            action, SimpleNamespace(is_cancelled=False), protected=(), locks=locks
        )

    assert checks == 3
    assert target.read_text(encoding="utf-8") == "original"
    assert not list(tmp_path.glob(".snappy-copy-*"))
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


def _replace_existing_entry(tmp_path, *, contents="new"):
    source = tmp_path / "incoming"
    source.mkdir()
    (source / "app").mkdir()
    (source / "app" / "state.json").write_text(contents, encoding="utf-8")
    destination = tmp_path / "destination"
    destination.mkdir()
    target = destination / "app"
    target.mkdir()
    (target / "state.json").write_text("old", encoding="utf-8")
    locks = tmp_path / "locks"
    locks.mkdir()
    action = d.ReplaceLocalEntry(
        "copy",
        "Copy",
        source_directory=str(source),
        relative_path="app",
        destination=str(target),
    )
    result = execution_local_copy.run_local_replacement(
        action, SimpleNamespace(is_cancelled=False), protected=(), locks=locks
    )
    return target, result, locks


def test_previous_versions_are_registered_with_size_without_scanning_on_list(tmp_path, monkeypatch):
    target, result, locks = _replace_existing_entry(tmp_path)

    monkeypatch.setattr(
        execution_tree_versions,
        "_tree_size",
        lambda *_args, **_kwargs: pytest.fail("listing must not scan retained tree contents"),
    )
    versions = retained_tree_versions(locks)

    assert len(versions) == 1
    assert versions[0].destination == target
    recovery_path = versions[0].recovery_path
    assert recovery_path is not None
    assert recovery_path == result.recovery_path
    assert versions[0].size_bytes == len(b"old")
    assert versions[0].status == "valid"
    assert (recovery_path / "state.json").read_text(encoding="utf-8") == "old"


def test_retained_tree_size_is_recalculated_only_on_request(tmp_path):
    _, _, locks = _replace_existing_entry(tmp_path)
    [version] = retained_tree_versions(locks)
    assert version.recovery_path is not None
    with (version.recovery_path / "state.json").open("a", encoding="utf-8") as stream:
        stream.write(" update")

    [listed] = retained_tree_versions(locks)
    current_size = measure_retained_tree_version_size(locks, version.id)

    assert listed.size_bytes == len(b"old")
    assert current_size == len(b"old update")


def test_retained_tree_size_scan_can_be_cancelled(tmp_path):
    _, _, locks = _replace_existing_entry(tmp_path)
    [version] = retained_tree_versions(locks)
    cancelled = False
    visited = 0

    def is_cancelled():
        return cancelled

    def on_entry():
        nonlocal cancelled, visited
        visited += 1
        cancelled = True

    with pytest.raises(RetainedTreeSizeCancelled):
        measure_retained_tree_version_size(
            locks,
            version.id,
            is_cancelled=is_cancelled,
            on_entry=on_entry,
        )

    assert visited == 1


def test_manual_restore_retains_the_current_destination(tmp_path):
    from snappy.core.scripts.actions.local_copy import restore_retained_tree_version

    target, _, locks = _replace_existing_entry(tmp_path)
    [previous] = retained_tree_versions(locks)

    restore_retained_tree_version(
        previous.id,
        SimpleNamespace(is_cancelled=False),
        protected=(),
        locks=locks,
    )

    assert (target / "state.json").read_text(encoding="utf-8") == "old"
    versions = retained_tree_versions(locks)
    assert len(versions) == 2
    recovery_paths = [version.recovery_path for version in versions]
    assert all(path is not None for path in recovery_paths)
    retained_contents = {
        (path / "state.json").read_text(encoding="utf-8")
        for path in recovery_paths
        if path is not None
    }
    assert retained_contents == {"old", "new"}


@pytest.mark.parametrize("previous_is_directory", [False, True])
def test_restore_zip_previous_version_allows_entry_kind_changes(tmp_path, previous_is_directory):
    from snappy.core.scripts.actions.archives import run_zip_extraction
    from snappy.core.scripts.actions.local_copy import (
        restore_retained_tree_version,
    )

    destination = tmp_path / "destination"
    destination.mkdir()
    target = destination / "entry"
    if previous_is_directory:
        target.mkdir()
        (target / "old.txt").write_text("old directory", encoding="utf-8")
        zip_entries = {"entry": "new file"}
    else:
        target.write_text("old file", encoding="utf-8")
        zip_entries = {"entry/new.txt": "new directory"}
    archive = tmp_path / "replacement.zip"
    with ZipFile(archive, "w") as zipped:
        for name, contents in zip_entries.items():
            zipped.writestr(name, contents)
    locks = tmp_path / "locks"
    locks.mkdir()

    run_zip_extraction(
        d.ExtractZip(
            "zip",
            "Unzip",
            archive=str(archive),
            destination=d.ZipDestination.CUSTOM,
            custom_directory=str(destination),
            replace_contents=True,
        ),
        tmp_path,
        SimpleNamespace(is_cancelled=False),
        protected=(),
        locks=locks,
    )
    [previous] = retained_tree_versions(locks)
    assert previous.recovery_path is not None

    restore_retained_tree_version(
        previous.id,
        SimpleNamespace(is_cancelled=False),
        protected=(),
        locks=locks,
    )

    assert target.is_dir() is previous_is_directory
    if previous_is_directory:
        assert (target / "old.txt").read_text(encoding="utf-8") == "old directory"
        assert previous.recovery_path.is_dir()
    else:
        assert target.read_text(encoding="utf-8") == "old file"
        assert previous.recovery_path.is_file()
    [current] = [version for version in retained_tree_versions(locks) if version.id != previous.id]
    assert current.recovery_path is not None
    assert current.recovery_path.is_dir() is (not previous_is_directory)
    if previous_is_directory:
        assert current.recovery_path.read_text(encoding="utf-8") == "new file"
    else:
        assert (current.recovery_path / "new.txt").read_text(encoding="utf-8") == "new directory"


def test_deleting_parent_retained_version_preserves_nested_registered_version(tmp_path):
    target, inner_result, locks = _replace_existing_entry(tmp_path)
    [inner] = retained_tree_versions(locks)
    assert inner_result.recovery_path is not None

    outer_source = tmp_path / "outer-source"
    outer_source.mkdir()
    (outer_source / "new.txt").write_text("replacement", encoding="utf-8")
    outer_action = d.ReplaceLocalEntry(
        "outer-copy",
        "Replace folder",
        source_directory=str(tmp_path),
        relative_path="outer-source",
        destination=str(target.parent),
    )
    execution_local_copy.run_local_replacement(
        outer_action,
        SimpleNamespace(is_cancelled=False),
        protected=(),
        locks=locks,
    )
    versions = retained_tree_versions(locks)
    outer = next(version for version in versions if version.id != inner.id)
    assert outer.recovery_path is not None
    nested_recovery = outer.recovery_path / inner_result.recovery_path.relative_to(target.parent)
    assert (nested_recovery / "state.json").read_text(encoding="utf-8") == "old"

    with pytest.raises(ValueError, match="separately registered retained versions"):
        delete_retained_tree_version(locks, outer.id)

    assert outer.recovery_path.is_dir()
    assert (nested_recovery / "state.json").read_text(encoding="utf-8") == "old"
    assert {version.id for version in retained_tree_versions(locks)} == {inner.id, outer.id}


def test_manual_delete_removes_only_the_selected_registered_version(tmp_path):
    _, result, locks = _replace_existing_entry(tmp_path)
    unrelated = result.path.parent / ".snappy-copy-unregistered"
    unrelated.mkdir()
    (unrelated / "keep.txt").write_text("keep", encoding="utf-8")
    [version] = retained_tree_versions(locks)

    delete_retained_tree_version(locks, version.id)

    assert retained_tree_versions(locks) == ()
    assert not result.recovery_path.exists()
    assert (unrelated / "keep.txt").read_text(encoding="utf-8") == "keep"


def test_removing_damaged_version_reference_leaves_every_filesystem_entry_untouched(
    tmp_path,
):
    _, result, locks = _replace_existing_entry(tmp_path)
    [version] = retained_tree_versions(locks)
    assert result.recovery_path is not None
    detached = result.recovery_path.with_name("manually-moved-copy")
    result.recovery_path.rename(detached)
    result.recovery_path.mkdir()
    user_data = result.recovery_path / "user-data.txt"
    user_data.write_text("keep", encoding="utf-8")
    [damaged] = retained_tree_versions(locks)
    assert damaged.status == "damaged"

    remove_retained_tree_version_reference(locks, version.id)

    assert retained_tree_versions(locks) == ()
    assert user_data.read_text(encoding="utf-8") == "keep"
    assert (detached / "state.json").read_text(encoding="utf-8") == "old"
    assert version.stage is not None and version.stage.exists()


def test_windows_manual_delete_removes_retained_directory_without_posix_primitives(
    tmp_path, monkeypatch
):
    _, result, locks = _replace_existing_entry(tmp_path)
    [version] = retained_tree_versions(locks)
    assert result.recovery_path.is_dir()
    monkeypatch.setattr(execution_tree_versions, "_is_windows", lambda: True)
    monkeypatch.setattr(shutil.rmtree, "avoids_symlink_attacks", False)

    delete_retained_tree_version(locks, version.id)

    assert not result.recovery_path.exists()
    assert retained_tree_versions(locks) == ()


def test_windows_manual_delete_preserves_retained_tree_with_reparse_point(tmp_path, monkeypatch):
    _, result, locks = _replace_existing_entry(tmp_path)
    [version] = retained_tree_versions(locks)
    assert result.recovery_path.is_dir()
    sentinel = result.recovery_path / "state.json"
    monkeypatch.setattr(execution_tree_cleanup, "contains_reparse_points", lambda _path: True)
    monkeypatch.setattr(execution_tree_versions, "_is_windows", lambda: True)
    monkeypatch.setattr(shutil.rmtree, "avoids_symlink_attacks", False)

    with pytest.raises(ValueError, match="reparse point"):
        delete_retained_tree_version(locks, version.id)

    [pending] = retained_tree_versions(locks)
    assert pending.id == version.id
    assert pending.status == "valid"
    assert result.recovery_path.is_dir()
    assert sentinel.read_text(encoding="utf-8") == "old"


def test_catalogue_sync_excludes_registered_snappy_previous_versions(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    target = source / "app"
    target.mkdir()
    (target / "config.json").write_text("old", encoding="utf-8")
    catalogue = SnapshotCatalogue(tmp_path / "catalogue", SnapshotSettings())
    snapshot = catalogue.create_snapshot(
        snap_id="snapshot", name="Snapshot", directory_paths=[source]
    )

    incoming = tmp_path / "incoming"
    incoming.mkdir()
    replacement = incoming / "app"
    replacement.mkdir()
    (replacement / "config.json").write_text("new", encoding="utf-8")
    locks = tmp_path / "script-locks"
    locks.mkdir()
    action = d.ReplaceLocalEntry(
        "replace",
        "Replace",
        source_directory=str(incoming),
        relative_path="app",
        destination=str(target),
    )
    execution_local_copy.run_local_replacement(
        action, SimpleNamespace(is_cancelled=False), protected=(), locks=locks
    )

    entries = execution_tree_versions.retained_tree_exclusion_entries(locks)
    assert len(entries) == 1
    plan = catalogue.get_sync_plan(snapshot.id, additional_excluded_source_entries=entries)
    monkeypatch.setattr("snappy.model.catalogue.commands.log_action", lambda *_args: None)
    sync_snapshot(catalogue, snapshot, plan, retained_tree_locks=locks)

    updated = catalogue.get_by_id(snapshot.id)
    assert updated is not None
    assert set(updated.directories[0].integrity_manifest) == {
        ".",
        "app",
        "app/config.json",
    }
    assert entries[0][0].is_dir()
    assert (entries[0][0] / "previous" / "config.json").read_text(encoding="utf-8") == "old"


def test_local_backup_setting_controls_only_registered_previous_versions(tmp_path):
    target, _, locks = _replace_existing_entry(tmp_path)
    source = target.parent
    unregistered = source / ".snappy-copy-user-data"
    unregistered.mkdir()
    (unregistered / "keep.txt").write_text("keep", encoding="utf-8")
    snappy_original = source / "config_bck_j0Z9wv"
    snappy_original.write_text("pyliz old", encoding="utf-8")
    identity = snappy_original.lstat()
    retained_original_entries = ((snappy_original, identity.st_dev, identity.st_ino),)
    backup_directory = tmp_path / "backups"
    backup_directory.mkdir()

    archives = []
    for include_previous in (False, True):
        action = d.CreateBackup(
            "backup",
            "Backup",
            source=d.TargetSource.LOCAL_FOLDER,
            local_folder=str(source),
            backup_directory=str(backup_directory),
            include_previous_versions=include_previous,
        )
        result = execution_local_copy.run_local_backup(
            action,
            SimpleNamespace(is_cancelled=False),
            protected=(),
            locks=locks,
            retained_original_entries=retained_original_entries,
        )
        assert result.archive is not None
        archives.append(result.archive)

    with ZipFile(archives[0]) as zipped:
        names = set(zipped.namelist())
        assert not any("/previous/state.json" in name for name in names)
        assert not any("/config_bck_j0Z9wv" in name for name in names)
        assert zipped.read(f"{source.name}/.snappy-copy-user-data/keep.txt") == b"keep"
    with ZipFile(archives[1]) as zipped:
        names = set(zipped.namelist())
        assert any("/previous/state.json" in name for name in names)
        assert zipped.read(f"{source.name}/config_bck_j0Z9wv") == b"pyliz old"
        assert zipped.read(f"{source.name}/.snappy-copy-user-data/keep.txt") == b"keep"


def test_local_backup_does_not_exclude_a_reused_snappy_retained_path(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    backup_directory = tmp_path / "backups"
    backup_directory.mkdir()
    locks = tmp_path / "locks"
    locks.mkdir()
    retained = source / "managed-copy"
    retained.mkdir()
    (retained / "old.txt").write_text("old", encoding="utf-8")
    previous_identity = retained.lstat()
    retired = source / "renamed-old-copy"
    retained.rename(retired)
    retained.mkdir()
    (retained / "user.txt").write_text("user data", encoding="utf-8")
    action = d.CreateBackup(
        "backup",
        "Backup",
        source=d.TargetSource.LOCAL_FOLDER,
        local_folder=str(source),
        backup_directory=str(backup_directory),
    )

    result = execution_local_copy.run_local_backup(
        action,
        SimpleNamespace(is_cancelled=False),
        protected=(),
        locks=locks,
        retained_original_entries=((retained, previous_identity.st_dev, previous_identity.st_ino),),
    )

    assert result.archive is not None
    with ZipFile(result.archive) as zipped:
        assert zipped.read(f"{source.name}/managed-copy/user.txt") == b"user data"
        assert zipped.read(f"{source.name}/renamed-old-copy/old.txt") == b"old"


def test_local_backup_aborts_if_snappy_retained_path_changes_while_archiving(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    backup_directory = tmp_path / "backups"
    backup_directory.mkdir()
    locks = tmp_path / "locks"
    locks.mkdir()
    retained = source / "managed-copy"
    retained.mkdir()
    (retained / "old.txt").write_text("old", encoding="utf-8")
    identity = retained.lstat()
    retired = source / "renamed-old-copy"
    write_verified_zip = execution_local_copy.write_verified_zip

    def replace_retained_path(*args, **kwargs):
        result = write_verified_zip(*args, **kwargs)
        retained.rename(retired)
        retained.mkdir()
        (retained / "user.txt").write_text("user data", encoding="utf-8")
        return result

    monkeypatch.setattr(execution_local_copy, "write_verified_zip", replace_retained_path)
    action = d.CreateBackup(
        "backup",
        "Backup",
        source=d.TargetSource.LOCAL_FOLDER,
        local_folder=str(source),
        backup_directory=str(backup_directory),
    )

    with pytest.raises(ValueError, match="A retained original changed while archiving"):
        execution_local_copy.run_local_backup(
            action,
            SimpleNamespace(is_cancelled=False),
            protected=(),
            locks=locks,
            retained_original_entries=((retained, identity.st_dev, identity.st_ino),),
        )

    assert not list(backup_directory.glob("*.zip"))
    assert (retained / "user.txt").read_text(encoding="utf-8") == "user data"


def test_create_backup_setting_round_trips_and_old_json_defaults_to_excluded(tmp_path):
    import json

    now = datetime.now(UTC)
    action = d.CreateBackup(
        "backup",
        "Backup",
        source=d.TargetSource.LOCAL_FOLDER,
        local_folder=str(tmp_path / "source"),
        backup_directory=str(tmp_path / "backups"),
        include_previous_versions=True,
    )
    script = d.Script(
        "job",
        "Job",
        "",
        now,
        now,
        (d.ManualTrigger("go", "Go"), action),
    )
    encoded = serialize_resource(script)
    assert deserialize_resource(encoded) == script

    default_backup = d.CreateBackup(
        "backup-default",
        "Backup",
        source=d.TargetSource.LOCAL_FOLDER,
        local_folder=str(tmp_path / "source"),
        backup_directory=str(tmp_path / "backups"),
    )
    default_script = d.Script(
        "job-default",
        "Job",
        "",
        now,
        now,
        (d.ManualTrigger("go", "Go"), default_backup),
    )
    default_document = json.loads(serialize_resource(default_script))
    default_node = next(
        node for node in default_document["data"]["nodes"] if node["type"] == "create_backup"
    )
    assert "include_previous_versions" not in default_node["parameters"]

    document = json.loads(encoded)
    backup_node = next(
        node for node in document["data"]["nodes"] if node["type"] == "create_backup"
    )
    del backup_node["parameters"]["include_previous_versions"]

    decoded = deserialize_resource(json.dumps(document).encode("utf-8"))
    decoded_backup = next(node for node in decoded.nodes if isinstance(node, d.CreateBackup))
    assert decoded_backup.include_previous_versions is False


@pytest.mark.parametrize("include_previous", [False, True])
@pytest.mark.parametrize(
    ("action_type", "content", "options"),
    [
        (d.ReplaceText, "obsolete", {"find": "obsolete", "replacement": "current"}),
        (d.ReplaceRegex, "obsolete", {"pattern": "obso.*", "replacement": "current"}),
        (d.SetIni, "[main]\nkey=obsolete\n", {"section": "main", "key": "key", "value": "current"}),
        (d.SetJson, '{"key":"obsolete"}', {"key": "key", "value": "current"}),
    ],
)
def test_text_originals_obey_backup_setting_in_same_run(
    tmp_path, include_previous, action_type, content, options
):
    from snappy.core.scripts.actions.files import FileActionHandler
    from snappy.core.scripts.recovery.publication import ExecutionPublications

    history = ExecutionHistory(tmp_path / "history.db")
    publications = ExecutionPublications(history)
    source = tmp_path / "source"
    source.mkdir()
    filename = {d.SetIni: "config.ini", d.SetJson: "config.json"}.get(action_type, "config")
    (source / filename).write_text(content)
    similar_folder = source / ".snappy-replacement-user"
    similar_folder.mkdir()
    (similar_folder / "keep").write_text("user file")
    backups = tmp_path / "backups"
    backups.mkdir()
    now = datetime.now(UTC)
    script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("go", "Go"),))
    run = d.Execution(uuid4().hex, script, "go", now)
    lease = history.begin(run)
    task = SimpleNamespace(is_cancelled=False)
    try:
        edit = action_type(
            "edit",
            "Edit",
            target=d.FileTarget(d.FileLocation.WORKING_DIRECTORY, filename),
            **options,
        )
        FileActionHandler(publications, run.id, source)(edit, task)
        backup = d.CreateBackup(
            "backup",
            "Backup",
            source=d.TargetSource.LOCAL_FOLDER,
            local_folder=str(source),
            backup_directory=str(backups),
            include_previous_versions=include_previous,
        )
        result = execution_local_copy.run_local_backup(
            backup,
            task,
            protected=(),
            locks=history.locks,
            publications=publications,
        )
        with ZipFile(result.archive) as archive:
            members = [archive.read(name) for name in archive.namelist()]
    finally:
        lease.close()
    assert any(b"current" in value for value in members)
    assert any(b"obsolete" in value for value in members) is include_previous
    assert b"user file" in members

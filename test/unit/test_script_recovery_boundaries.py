"""Registered previous versions stay outside live copies, captures and archives."""

from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from pylizlib.core.os.snap import SnapshotCatalogue, SnapshotSettings

from snappy.domain import script_definitions as d
from snappy.model import catalogue_commands
from snappy.model.script_management.catalogue_backup import CatalogueBackupHandler
from snappy.model.script_management.execution_local_copy import (
    restore_retained_tree_version,
    run_local_backup,
    run_local_replacement,
)
from snappy.model.script_management.execution_tree_versions import (
    delete_catalogue_retained_original,
    delete_retained_tree_version,
    retained_tree_exclusion_entries,
    retained_tree_versions,
)

TASK = SimpleNamespace(is_cancelled=False)


@pytest.fixture
def workspace():
    # Snapshot destination validation requires real paths outside OS-managed temp.
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(
        prefix=".recovery-test-", dir=Path(__file__).resolve().parents[2]
    ) as root:
        yield Path(root)


def replace(source, target, locks):
    return run_local_replacement(
        d.ReplaceLocalEntry(
            "replace",
            "Replace",
            source_directory=str(source.parent),
            relative_path=source.name,
            destination=str(target),
        ),
        TASK,
        protected=(),
        locks=locks,
    )


@pytest.fixture
def layout(workspace, monkeypatch):
    home = workspace / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    source = workspace / "source"
    source.mkdir()
    (source / "a").write_text("original")
    incoming = workspace / "incoming"
    incoming.mkdir()
    (incoming / "a").write_text("current")
    locks = workspace / "locks"
    locks.mkdir()
    backups = workspace / "backups"
    backups.mkdir()
    catalogue = SnapshotCatalogue(workspace / "catalogue", SnapshotSettings(backup_path=backups))
    snapshot = catalogue.create_snapshot(
        snap_id="original", name="Original", directory_paths=[source]
    )
    return SimpleNamespace(
        source=source,
        incoming=incoming,
        catalogue=catalogue,
        snapshot=snapshot,
        locks=locks,
        root=workspace,
        backups=backups,
    )


@pytest.mark.parametrize("operation", ["create", "duplicate", "edit", "sync"])
def test_snapshot_capture_excludes_registered_script_versions(layout, operation):
    source = layout.source
    catalogue = layout.catalogue
    if operation == "edit":
        source = layout.root / "other-source"
        source.mkdir()
        (source / "a").write_text("original")
    replace(layout.incoming / "a", source / "a", layout.locks)
    (source / ".snappy-copy-user").mkdir()
    form = catalogue_commands.local_duplicate_form(catalogue, layout.snapshot)
    form["directories"] = [str(source)]
    if operation == "create":
        snapshot = catalogue_commands.create_snapshot(
            catalogue, form, retained_tree_locks=layout.locks
        )
    elif operation == "duplicate":
        snapshot = catalogue_commands.duplicate_snapshot(
            catalogue, layout.snapshot, local_form=form, retained_tree_locks=layout.locks
        )
        assert snapshot is not None
    elif operation == "edit":
        catalogue_commands.edit_snapshot(
            catalogue, layout.snapshot, form, retained_tree_locks=layout.locks
        )
        snapshot = catalogue.get_by_id(layout.snapshot.id)
    else:
        plan = catalogue.get_sync_plan(
            layout.snapshot.id,
            additional_excluded_source_entries=retained_tree_exclusion_entries(layout.locks),
        )
        catalogue_commands.sync_snapshot(
            catalogue, layout.snapshot, plan, retained_tree_locks=layout.locks
        )
        snapshot = catalogue.get_by_id(layout.snapshot.id)
    assert snapshot is not None
    stored = catalogue.path_catalogue / snapshot.folder_name
    assert [path.read_text() for path in stored.rglob("a")] == ["current"]
    assert not list(stored.rglob("previous"))
    assert list(stored.rglob(".snappy-copy-user"))


def test_associated_backup_excludes_script_recovery(layout):
    replace(layout.incoming / "a", layout.source / "a", layout.locks)
    handler = CatalogueBackupHandler(
        lambda _: layout.catalogue, None, retained_tree_locks=layout.locks
    )
    action = d.CreateBackup(
        "backup",
        "Backup",
        catalogue_id="cat",
        snapshot_id=layout.snapshot.id,
        backup_type=d.BackupType.LOCAL_FOLDERS,
    )
    result = handler(action, TASK)
    with ZipFile(result.archive) as archive:
        assert not any(".snappy-copy-" in name for name in archive.namelist())
        [current] = [name for name in archive.namelist() if name.endswith("/a")]
        assert archive.read(current) == b"current"


def test_recursive_copy_does_not_duplicate_recovery_stage(layout):
    replace(layout.incoming / "a", layout.source / "a", layout.locks)
    (layout.source / ".snappy-copy-user").mkdir()
    clone = layout.root / "clone"
    replace(layout.source, clone, layout.locks)
    assert sorted(path.name for path in clone.iterdir()) == [".snappy-copy-user", "a"]
    assert (clone / "a").read_text() == "current"


@pytest.mark.parametrize("owner", ["snappy", "pylizlib"])
def test_delete_outer_version_preserves_nested_original(layout, owner):
    if owner == "snappy":
        replace(layout.incoming / "a", layout.source / "a", layout.locks)
        [inner] = retained_tree_versions(layout.locks)
        relative = inner.recovery_path.relative_to(layout.source)
        original = "original"
    else:
        (layout.source / "a").write_text("local original")
        layout.catalogue.install(layout.snapshot, clear_destination=False)
        [inner] = layout.catalogue.list_retained_originals()
        relative = inner.retained_path.relative_to(layout.source)
        original = "local original"
    replace(layout.incoming, layout.source, layout.locks)
    outer = next(v for v in retained_tree_versions(layout.locks) if v.destination == layout.source)
    with pytest.raises(ValueError, match="registered retained versions"):
        delete_retained_tree_version(layout.locks, outer.id)
    assert (outer.recovery_path / relative).read_text() == original
    assert (layout.source / "a").read_text() == "current"


def test_local_backup_excludes_pylizlib_original(layout):
    (layout.source / "a").write_text("local original")
    layout.catalogue.install(layout.snapshot, clear_destination=False)
    [record] = layout.catalogue.list_retained_originals()
    action = d.CreateBackup(
        "backup",
        "Backup",
        source=d.TargetSource.LOCAL_FOLDER,
        local_folder=str(layout.source),
        backup_directory=str(layout.backups),
    )
    result = run_local_backup(
        action,
        TASK,
        protected=(),
        locks=layout.locks,
        retained_original_entries=((record.retained_path, record.device, record.inode),),
    )
    with ZipFile(result.archive) as archive:
        assert not any(name.endswith(record.retained_path.name) for name in archive.namelist())
        [current] = [name for name in archive.namelist() if name.endswith("/a")]
        assert archive.read(current) == b"original"


def test_catalogue_original_removal_preserves_moved_script_recovery(layout):
    (layout.source / "a").write_text("unique local data")
    replace(layout.incoming / "a", layout.source / "a", layout.locks)
    [inner] = retained_tree_versions(layout.locks)
    relative = inner.recovery_path.relative_to(layout.source)
    layout.catalogue.install(layout.snapshot, clear_destination=True)
    [outer] = layout.catalogue.list_retained_originals()

    with pytest.raises(ValueError, match=inner.id):
        delete_catalogue_retained_original(layout.catalogue, outer.record_id, locks=layout.locks)
    assert (outer.retained_path / relative).read_text() == "unique local data"
    assert (layout.source / "a").read_text() == "original"


def test_recursive_copy_and_zip_omit_library_original(layout):
    (layout.source / "a").write_text("displaced")
    layout.catalogue.install(layout.snapshot, clear_destination=False)
    [original] = layout.catalogue.list_retained_originals()
    clone = layout.root / "clone"
    replace(layout.source, clone, layout.locks)

    result = run_local_backup(
        d.CreateBackup(
            "backup",
            "Backup",
            source=d.TargetSource.LOCAL_FOLDER,
            local_folder=str(clone),
            backup_directory=str(layout.backups),
        ),
        TASK,
        protected=(),
        locks=layout.locks,
    )
    with ZipFile(result.archive) as archive:
        assert archive.read("clone/a") == b"original"
        assert not any(b"displaced" == archive.read(name) for name in archive.namelist())
    assert original.retained_path.read_text() == "displaced"


@pytest.mark.parametrize("library", [False, True])
def test_restore_outer_then_backup_excludes_relocated_recovery(layout, library):
    if library:
        (layout.source / "a").write_text("displaced")
        layout.catalogue.install(layout.snapshot, clear_destination=False)
        [inner] = layout.catalogue.list_retained_originals()
        inner_path = inner.retained_path
        expected, preserved = "original", "displaced"
    else:
        replace(layout.incoming / "a", layout.source / "a", layout.locks)
        [inner] = retained_tree_versions(layout.locks)
        inner_path = inner.recovery_path
        expected, preserved = "current", "original"

    relative = inner_path.relative_to(layout.source)
    (layout.source / ".snappy-copy-user").mkdir()
    replace(layout.incoming, layout.source, layout.locks)
    outer = next(v for v in retained_tree_versions(layout.locks) if v.destination == layout.source)
    restore_retained_tree_version(outer.id, TASK, protected=(), locks=layout.locks)

    result = run_local_backup(
        d.CreateBackup(
            "backup",
            "Backup",
            source=d.TargetSource.LOCAL_FOLDER,
            local_folder=str(layout.source),
            backup_directory=str(layout.backups),
        ),
        TASK,
        protected=(),
        locks=layout.locks,
    )
    with ZipFile(result.archive) as archive:
        assert archive.read("source/a") == expected.encode()
        assert "source/.snappy-copy-user/" in archive.namelist()
        assert f"source/{relative.as_posix()}" not in archive.namelist()
        assert all(archive.read(name) != preserved.encode() for name in archive.namelist())
    assert (outer.recovery_path / relative).read_text() == preserved


@pytest.mark.parametrize("restore", [False, True])
def test_copy_preserves_hard_link_to_library_original(layout, restore):
    local = layout.source / "a"
    local.write_text("local content")
    (layout.source / "keep.txt").hardlink_to(local)
    layout.catalogue.install(layout.snapshot, clear_destination=False)
    [original] = layout.catalogue.list_retained_originals()
    assert original.retained_path.samefile(layout.source / "keep.txt")

    if restore:
        replace(layout.incoming, layout.source, layout.locks)
        outer = next(
            v for v in retained_tree_versions(layout.locks) if v.destination == layout.source
        )
        restore_retained_tree_version(outer.id, TASK, protected=(), locks=layout.locks)
        result = layout.source
        parked = outer.recovery_path / original.retained_path.name
        assert parked.read_text() == "local content"
    else:
        result = layout.root / "clone"
        replace(layout.source, result, layout.locks)

    assert {path.name for path in result.iterdir()} == {"a", "keep.txt"}
    assert (result / "a").read_text() == "original"
    assert (result / "keep.txt").read_text() == "local content"

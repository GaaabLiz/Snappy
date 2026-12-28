"""Keep the moved original available across the publication commit window."""

import json
import os
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from pylizlib.core.os.filesystem.atomic import AtomicFile

from snappy.core.scripts import domain as d
from snappy.core.scripts.actions.archives import run_zip_extraction
from snappy.core.scripts.actions.local_copy import run_local_replacement
from snappy.core.scripts.recovery import tree_publication as execution_tree_publication


class _SimulatedCrash(BaseException):
    """Stop publication after a replacement is visible but before journal commit."""


@pytest.mark.skipif(os.name == "nt", reason="Windows sharing flags prevent this open-handle race.")
@pytest.mark.parametrize("kind", ["copy", "zip"])
def test_late_write_before_journal_commit_remains_in_recovery_copy(tmp_path, monkeypatch, kind):
    destination = tmp_path / "destination"
    destination.mkdir()
    target = destination / "entry.txt"
    target.write_text("original", encoding="utf-8")
    locks = tmp_path / "locks"
    locks.mkdir()
    if kind == "copy":
        source = tmp_path / "source"
        source.mkdir()
        (source / "entry.txt").write_text("replacement", encoding="utf-8")
        action = d.ReplaceLocalEntry(
            "copy",
            "Copy",
            source_directory=str(source),
            relative_path="entry.txt",
            destination=str(target),
        )
    else:
        archive = tmp_path / "input.zip"
        with ZipFile(archive, "w") as zipped:
            zipped.writestr("entry.txt", "replacement")
        action = d.ExtractZip(
            "zip",
            "Extract",
            archive=archive.name,
            destination=d.ZipDestination.CUSTOM,
            custom_directory=str(destination),
            replace_contents=True,
        )

    task = SimpleNamespace(is_cancelled=False)
    write_record = AtomicFile.write_bytes
    updated = False
    with target.open("r+b") as editor:

        def write_and_interleave_late_save(path, contents):
            nonlocal updated
            if json.loads(contents).get("done") is True:
                assert not updated
                editor.seek(0)
                editor.write(b"late save")
                editor.truncate()
                editor.flush()
                updated = True
            return write_record(path, contents)

        monkeypatch.setattr(
            execution_tree_publication.AtomicFile,
            "write_bytes",
            staticmethod(write_and_interleave_late_save),
        )
        if kind == "copy":
            result = run_local_replacement(action, task, protected=(), locks=locks)
            recovery = result.recovery_path
        else:
            result = run_zip_extraction(action, tmp_path, task, protected=(), locks=locks)
            recovery = result.recovery_path / target.name if result.recovery_path else None

    assert updated
    assert target.read_text(encoding="utf-8") == "replacement"
    assert recovery is not None
    assert recovery.read_text(encoding="utf-8") == "late save"
    assert not list(locks.glob("tree-publication-*.json"))
    stage = recovery.parent if kind == "copy" else recovery.parent.parent
    assert {path.name for path in stage.iterdir()} == {"previous"}


@pytest.mark.skipif(os.name == "nt", reason="Windows sharing flags prevent this open-handle race.")
@pytest.mark.parametrize("kind", ["copy", "zip"])
def test_rollback_cleanup_keeps_late_write_in_registered_recovery_copy(tmp_path, monkeypatch, kind):
    from snappy.core.scripts.actions import archives as execution_zip
    from snappy.core.scripts.actions import local_copy as execution_local_copy
    from snappy.core.scripts.recovery.tree_versions import (
        delete_retained_tree_version,
        retained_tree_versions,
    )

    destination = tmp_path / "destination"
    destination.mkdir()
    target = destination / "entry.txt"
    target.write_text("original", encoding="utf-8")
    source = tmp_path / "source"
    source.mkdir()
    (source / "entry.txt").write_text("replacement", encoding="utf-8")
    archive = tmp_path / "input.zip"
    with ZipFile(archive, "w") as zipped:
        zipped.writestr("entry.txt", "replacement")
    locks = tmp_path / "locks"
    locks.mkdir()
    task = SimpleNamespace(is_cancelled=False)
    action = (
        d.ReplaceLocalEntry(
            "copy",
            "Copy",
            source_directory=str(source),
            relative_path="entry.txt",
            destination=str(target),
        )
        if kind == "copy"
        else d.ExtractZip(
            "zip",
            "Extract",
            archive=archive.name,
            destination=d.ZipDestination.CUSTOM,
            custom_directory=str(destination),
            replace_contents=True,
        )
    )

    real_move = execution_tree_publication.rename_and_sync
    editor = None
    published = False

    def publish_then_fail(source_path, destination_path, **kwargs):
        nonlocal editor, published
        result = real_move(source_path, destination_path, **kwargs)
        if destination_path == target and not published:
            published = True
            editor = target.open("r+b")
            raise OSError("force rollback after publication")
        return result

    module = execution_local_copy if kind == "copy" else execution_zip
    monkeypatch.setattr(module, "rename_and_sync", publish_then_fail)
    real_remove_journal = execution_tree_publication._remove_journal

    def interrupt_cleanup(_journal):
        raise _SimulatedCrash

    monkeypatch.setattr(execution_tree_publication, "_remove_journal", interrupt_cleanup)
    with pytest.raises(_SimulatedCrash):
        if kind == "copy":
            run_local_replacement(action, task, protected=(), locks=locks)
        else:
            run_zip_extraction(action, tmp_path, task, protected=(), locks=locks)

    assert published and editor is not None
    assert target.read_text(encoding="utf-8") == "original"
    [pending] = execution_tree_publication.pending_tree_publications(locks)
    assert pending.status == "cleanup_pending"
    editor.seek(0)
    editor.write(b"late save")
    editor.truncate()
    editor.flush()
    editor.close()

    monkeypatch.setattr(execution_tree_publication, "_remove_journal", real_remove_journal)
    assert execution_tree_publication.recover_tree_publications(locks) == ()
    [version] = retained_tree_versions(locks)
    assert version.role == "rollback"
    assert version.status == "valid"
    assert version.recovery_path is not None
    assert version.recovery_path.read_text(encoding="utf-8") == "late save"
    assert target.read_text(encoding="utf-8") == "original"
    assert not list(locks.glob("tree-publication-*.json"))

    delete_retained_tree_version(locks, version.id)
    assert retained_tree_versions(locks) == ()


@pytest.mark.parametrize("kind", ["copy", "zip"])
def test_retained_version_registration_failure_remains_visible_and_retryable(
    tmp_path, monkeypatch, kind
):
    from snappy.core.scripts.recovery import tree_versions as execution_tree_versions
    from snappy.core.scripts.recovery.tree_versions import retained_tree_versions

    destination = tmp_path / "destination"
    destination.mkdir()
    target = destination / "entry.txt"
    target.write_text("original", encoding="utf-8")
    locks = tmp_path / "locks"
    locks.mkdir()
    task = SimpleNamespace(is_cancelled=False)

    if kind == "copy":
        source = tmp_path / "source"
        source.mkdir()
        (source / target.name).write_text("replacement", encoding="utf-8")
        action = d.ReplaceLocalEntry(
            "copy",
            "Copy",
            source_directory=str(source),
            relative_path=target.name,
            destination=str(target),
        )
    else:
        archive = tmp_path / "replacement.zip"
        with ZipFile(archive, "w") as zipped:
            zipped.writestr(target.name, "replacement")
        action = d.ExtractZip(
            "zip",
            "Extract",
            archive=archive.name,
            destination=d.ZipDestination.CUSTOM,
            custom_directory=str(destination),
            replace_contents=True,
        )

    def publish():
        if kind == "copy":
            return run_local_replacement(action, task, protected=(), locks=locks)
        return run_zip_extraction(action, tmp_path, task, protected=(), locks=locks)

    def fail_registration(*_args, **_kwargs):
        raise OSError("retained registry is not writable")

    with monkeypatch.context() as patch:
        patch.setattr(execution_tree_versions, "register_retained_tree_versions", fail_registration)
        publish()

    assert target.read_text(encoding="utf-8") == "replacement"
    assert retained_tree_versions(locks) == ()
    [pending] = execution_tree_publication.pending_tree_publications(locks)
    assert pending.status == "registration_pending"
    assert pending.problem is not None
    assert "retained registry is not writable" in pending.problem
    journal_record = json.loads(pending.journal.read_text(encoding="utf-8"))
    assert journal_record["done"] is True
    assert journal_record["outcome"] == "published"
    assert "retained registry is not writable" in journal_record["registration_error"]
    [entry] = pending.entries
    assert entry.destination == target
    assert entry.recovery_path.read_text(encoding="utf-8") == "original"

    assert execution_tree_publication.recover_tree_publication(locks, pending.journal) == ()
    assert execution_tree_publication.pending_tree_publications(locks) == ()
    [version] = retained_tree_versions(locks)
    assert version.status == "valid"
    assert version.recovery_path == entry.recovery_path
    assert version.recovery_path.read_text(encoding="utf-8") == "original"


@pytest.mark.parametrize("kind", ["copy", "zip"])
@pytest.mark.parametrize("has_original", [False, True])
@pytest.mark.parametrize("entry_type", ["file", "directory"])
def test_recovery_preserves_edited_published_tree(
    tmp_path, monkeypatch, kind, has_original, entry_type
):
    destination = tmp_path / "destination"
    destination.mkdir()
    target = destination / "package"
    source = tmp_path / "source"
    source_entry = source / "package"
    if entry_type == "directory":
        target_file = target / "nested" / "entry.txt"
        source_file = source_entry / "nested" / "entry.txt"
        source_file.parent.mkdir(parents=True)
    else:
        target_file = target
        source_file = source_entry
        source.mkdir()
    if has_original and entry_type == "directory":
        target_file.parent.mkdir(parents=True)
    if has_original:
        target_file.write_text("original", encoding="utf-8")

    source_file.write_text("replacement", encoding="utf-8")
    archive = tmp_path / "input.zip"
    with ZipFile(archive, "w") as zipped:
        archive_name = "package/nested/entry.txt" if entry_type == "directory" else "package"
        zipped.write(source_file, archive_name)

    if kind == "copy":
        action = d.ReplaceLocalEntry(
            "copy",
            "Copy",
            source_directory=str(source),
            relative_path="package",
            destination=str(target),
        )
    else:
        action = d.ExtractZip(
            "zip",
            "Extract",
            archive=archive.name,
            destination=d.ZipDestination.CUSTOM,
            custom_directory=str(destination),
            replace_contents=True,
        )

    locks = tmp_path / "locks"
    locks.mkdir()
    write_record = AtomicFile.write_bytes

    def interrupt_before_commit(path, contents):
        if json.loads(contents).get("done") is True:
            raise _SimulatedCrash
        return write_record(path, contents)

    monkeypatch.setattr(AtomicFile, "write_bytes", staticmethod(interrupt_before_commit))
    task = SimpleNamespace(is_cancelled=False)
    with pytest.raises(_SimulatedCrash):
        if kind == "copy":
            run_local_replacement(action, task, protected=(), locks=locks)
        else:
            run_zip_extraction(action, tmp_path, task, protected=(), locks=locks)

    [journal] = locks.glob("tree-publication-*.json")
    record = json.loads(AtomicFile.read_bytes(journal))
    stage = Path(record["stage"])
    published_identity = target_file.stat()
    target_file.write_text("edited after crash", encoding="utf-8")
    assert os.path.samestat(published_identity, target_file.stat())

    unresolved = execution_tree_publication.recover_tree_publications(locks)

    assert unresolved == (str(journal),)
    assert target_file.read_text(encoding="utf-8") == "edited after crash"
    assert journal.exists()
    assert stage.exists()
    if has_original:
        previous = stage / "previous"
        if kind == "zip":
            previous /= "package"
        previous_file = previous / "nested" / "entry.txt" if entry_type == "directory" else previous
        assert previous_file.read_text(encoding="utf-8") == "original"


def test_retained_version_registration_is_idempotent_after_recovery(tmp_path, monkeypatch):
    from snappy.core.scripts.recovery.tree_versions import retained_tree_versions

    destination = tmp_path / "destination"
    destination.mkdir()
    target = destination / "entry.txt"
    target.write_text("original", encoding="utf-8")
    source = tmp_path / "source"
    source.mkdir()
    (source / "entry.txt").write_text("replacement", encoding="utf-8")
    locks = tmp_path / "locks"
    locks.mkdir()
    action = d.ReplaceLocalEntry(
        "copy",
        "Copy",
        source_directory=str(source),
        relative_path="entry.txt",
        destination=str(target),
    )
    remove_journal = execution_tree_publication._remove_journal

    def crash_before_journal_removal(_journal):
        raise _SimulatedCrash

    monkeypatch.setattr(execution_tree_publication, "_remove_journal", crash_before_journal_removal)
    with pytest.raises(_SimulatedCrash):
        run_local_replacement(
            action, SimpleNamespace(is_cancelled=False), protected=(), locks=locks
        )

    [registered_before_recovery] = retained_tree_versions(locks)
    monkeypatch.setattr(execution_tree_publication, "_remove_journal", remove_journal)

    assert execution_tree_publication.recover_tree_publications(locks) == ()
    [registered_after_recovery] = retained_tree_versions(locks)
    assert registered_after_recovery == registered_before_recovery
    assert target.read_text(encoding="utf-8") == "replacement"


def test_partial_zip_rollback_retains_only_an_entry_that_reached_publication(tmp_path, monkeypatch):
    from snappy.core.scripts.recovery.tree_versions import retained_tree_versions

    locks = tmp_path / "locks"
    locks.mkdir()
    stage = tmp_path / ".snappy-zip-partial-publication"
    extracted = stage / "extracted"
    (stage / "previous").mkdir(parents=True)
    extracted.mkdir()
    (extracted / "first.txt").write_text("published", encoding="utf-8")
    unpublished = extracted / "unpublished"
    unpublished.mkdir()
    (unpublished / "large.bin").write_bytes(b"not published" * 1024)

    append_progress = execution_tree_publication._append_publication_progress
    rollback = execution_tree_publication._rollback

    def interrupt_before_second_entry(path, record, name, *, known_names=None):
        if name == "unpublished":
            raise _SimulatedCrash
        return append_progress(path, record, name, known_names=known_names)

    def interrupt_rollback(*_args, **_kwargs):
        raise _SimulatedCrash

    monkeypatch.setattr(
        execution_tree_publication, "_append_publication_progress", interrupt_before_second_entry
    )
    monkeypatch.setattr(execution_tree_publication, "_rollback", interrupt_rollback)
    with pytest.raises(_SimulatedCrash):
        execution_tree_publication.publish_tree(
            stage,
            "zip",
            [("first.txt", {}), ("unpublished", {})],
            locks,
            lambda: None,
        )

    assert (tmp_path / "first.txt").read_text(encoding="utf-8") == "published"
    monkeypatch.setattr(execution_tree_publication, "_rollback", rollback)

    assert execution_tree_publication.recover_tree_publications(locks) == ()
    [version] = retained_tree_versions(locks)
    assert version.role == "rollback"
    assert version.recovery_path is not None
    assert version.recovery_path.name == "first.txt"
    assert version.recovery_path.read_text(encoding="utf-8") == "published"
    assert not (extracted / "unpublished").exists()

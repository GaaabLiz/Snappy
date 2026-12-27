"""Flush staged trees before journaling or publishing them."""

import json
import stat

import pytest
from pylizlib.core.os.filesystem.atomic import AtomicFile

from snappy.model.script_management import execution_tree_publication as publication
from snappy.model.script_management.execution_file_action import FileActionCancelled


def test_staged_tree_flushes_files_before_directories_bottom_up(tmp_path, monkeypatch):
    stage = tmp_path / ".snappy-copy-test"
    nested = stage / "replacement" / "nested"
    nested.mkdir(parents=True)
    first = stage / "replacement" / "first.txt"
    second = nested / "second.txt"
    first.write_text("first", encoding="utf-8")
    second.write_text("second", encoding="utf-8")

    real_open = AtomicFile.open_file
    open_paths = {}
    calls = []

    def tracked_open(path, flags, mode=0o666):
        descriptor = real_open(path, flags, mode)
        open_paths[descriptor] = path
        return descriptor

    def record_file_sync(descriptor):
        calls.append(("file", open_paths[descriptor]))

    def record_directory_sync(path):
        calls.append(("directory", path))
        return True

    monkeypatch.setattr(AtomicFile, "open_file", staticmethod(tracked_open))
    monkeypatch.setattr(publication.os, "fsync", record_file_sync)
    monkeypatch.setattr(publication, "sync_directory", record_directory_sync)

    publication._sync_staged_tree(stage)

    assert {path for kind, path in calls if kind == "file"} == {first, second}
    assert [kind for kind, _ in calls] == ["file", "file", "directory", "directory", "directory"]
    assert [path for kind, path in calls if kind == "directory"] == [
        nested,
        stage / "replacement",
        stage,
    ]


def test_staged_tree_sync_preserves_read_only_file_mode(tmp_path):
    stage = tmp_path / ".snappy-copy-readonly"
    stage.mkdir()
    replacement = stage / "replacement"
    replacement.write_text("immutable source", encoding="utf-8")
    replacement.chmod(0o444)

    publication._sync_staged_tree(stage)

    assert stat.S_IMODE(replacement.stat().st_mode) == 0o444


@pytest.mark.parametrize("kind", ["copy", "zip"])
def test_publish_syncs_staged_tree_before_journal_and_renames(tmp_path, monkeypatch, kind):
    locks = tmp_path / "locks"
    locks.mkdir()
    target = tmp_path / "target.txt"
    target.write_text("original", encoding="utf-8")
    stage = tmp_path / f".snappy-{kind}-publication"
    stage.mkdir()
    if kind == "copy":
        replacement = stage / "replacement"
    else:
        replacement = stage / "extracted" / target.name
        replacement.parent.mkdir()
        (stage / "previous").mkdir()
    replacement.write_text("replacement", encoding="utf-8")
    expected = publication.capture_destination(target, lambda: None)
    events = []

    sync_staged_tree = publication._sync_staged_tree
    write_bytes = AtomicFile.write_bytes
    rename = publication.rename_and_sync

    def record_sync(path, check_stop):
        events.append("stage-sync")
        return sync_staged_tree(path, check_stop)

    def record_journal(path, contents, opener=None):
        if path.name.startswith("tree-publication-"):
            record = json.loads(contents)
            events.append("journal-done" if record["done"] else "journal-prepared")
        return write_bytes(path, contents, opener=opener)

    def record_rename(source, destination, **kwargs):
        events.append("rename")
        return rename(source, destination, **kwargs)

    monkeypatch.setattr(publication, "_sync_staged_tree", record_sync)
    monkeypatch.setattr(AtomicFile, "write_bytes", staticmethod(record_journal))

    publication.publish_tree(
        stage,
        kind,
        [(target.name, expected)],
        locks,
        lambda: None,
        move=record_rename,
    )

    assert events.index("stage-sync") < events.index("journal-prepared")
    assert events.index("journal-prepared") < events.index("rename")
    assert events.index("rename") < events.index("journal-done")
    assert target.read_text(encoding="utf-8") == "replacement"


def test_zip_publication_uses_linear_append_only_progress_journal(tmp_path, monkeypatch):
    locks = tmp_path / "locks"
    locks.mkdir()
    stage = tmp_path / ".snappy-zip-many-entries"
    extracted = stage / "extracted"
    (stage / "previous").mkdir(parents=True)
    extracted.mkdir()
    names = [f"entry-{index:03}.txt" for index in range(40)]
    entries = []
    for name in names:
        (extracted / name).write_text(name, encoding="utf-8")
        entries.append((name, {}))

    journal_writes = []
    appended_names = []
    write_bytes = AtomicFile.write_bytes
    append_progress = publication._append_publication_progress

    def record_journal(path, contents, opener=None):
        if path.name.startswith("tree-publication-"):
            journal_writes.append(len(contents))
        return write_bytes(path, contents, opener=opener)

    def record_progress(path, record, name, *, known_names=None):
        appended_names.append(name)
        return append_progress(path, record, name, known_names=known_names)

    monkeypatch.setattr(AtomicFile, "write_bytes", staticmethod(record_journal))
    monkeypatch.setattr(publication, "_append_publication_progress", record_progress)

    publication.publish_tree(stage, "zip", entries, locks, lambda: None)

    assert appended_names == names
    assert len(journal_writes) == 2  # Prepared and committed, independent of entry count.
    assert sum(journal_writes) < 40_000
    assert all((tmp_path / name).read_text(encoding="utf-8") == name for name in names)
    assert not list(locks.glob("tree-publication-*.json"))
    assert not stage.exists()


def test_torn_progress_append_does_not_authorize_an_entry(tmp_path):
    stage = tmp_path / ".snappy-zip-progress-recovery"
    stage.mkdir()
    record = {
        "entries": [("first", None, [1, 1]), ("second", None, [1, 2])],
        "publication_progress": publication.TREE_PUBLICATION_PROGRESS_FILENAME,
    }
    record["progress_identity"] = publication._create_publication_progress(stage)
    publication._append_publication_progress(stage, record, "first")
    progress = stage / publication.TREE_PUBLICATION_PROGRESS_FILENAME
    with progress.open("ab") as stream:
        stream.write(b'{"name":"second","state":"publishing"')

    assert publication._publication_states(stage, record) == {
        "first": "publishing",
        "second": "staged",
    }


def test_stage_sync_failure_keeps_original_and_does_not_journal(tmp_path, monkeypatch):
    locks = tmp_path / "locks"
    locks.mkdir()
    target = tmp_path / "target.txt"
    target.write_text("original", encoding="utf-8")
    stage = tmp_path / ".snappy-copy-failed-sync"
    stage.mkdir()
    (stage / "replacement").write_text("replacement", encoding="utf-8")
    expected = publication.capture_destination(target, lambda: None)

    def fail_sync(_descriptor):
        raise OSError("content flush failed")

    monkeypatch.setattr(publication.os, "fsync", fail_sync)

    with pytest.raises(OSError, match="content flush failed"):
        publication.publish_tree(stage, "copy", [(target.name, expected)], locks, lambda: None)

    assert target.read_text(encoding="utf-8") == "original"
    assert not list(locks.glob("tree-publication-*.json"))
    assert not stage.exists()


def test_stop_during_stage_sync_keeps_original_and_removes_unpublished_stage(tmp_path, monkeypatch):
    locks = tmp_path / "locks"
    locks.mkdir()
    target = tmp_path / "target.txt"
    target.write_text("original", encoding="utf-8")
    stage = tmp_path / ".snappy-copy-cancelled-sync"
    stage.mkdir()
    (stage / "replacement").write_text("replacement", encoding="utf-8")
    expected = publication.capture_destination(target, lambda: None)

    monkeypatch.setattr(publication, "_check_destination", lambda *args, **kwargs: None)

    def stop():
        raise FileActionCancelled("Script action cancelled")

    with pytest.raises(FileActionCancelled):
        publication.publish_tree(stage, "copy", [(target.name, expected)], locks, stop)

    assert target.read_text(encoding="utf-8") == "original"
    assert not list(locks.glob("tree-publication-*.json"))
    assert not stage.exists()

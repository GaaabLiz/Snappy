"""Deletion recovery uses only a disposable test directory."""

import hashlib

import pytest

from snappy.model.script_management.definition_journal import (
    DefinitionJournal,
    JournalEntry,
    PendingTransactionError,
)


def test_deletion_is_completed_after_interruption(tmp_path, monkeypatch):
    journal_dir = tmp_path / "journal"
    journal_dir.mkdir()
    target = tmp_path / "definition.json"
    contents = b"original definition"
    target.write_bytes(contents)
    journal = DefinitionJournal(journal_dir, lambda kind, identity: target, lambda path: None)
    entry = JournalEntry("variables", "EXAMPLE", hashlib.sha256(contents).hexdigest(), None)
    write_manifest = journal._write_manifest

    def fail_before_done(transaction_id, state, entries):
        if state == "done":
            raise OSError("injected interruption")
        write_manifest(transaction_id, state, entries)

    with monkeypatch.context() as patch:
        patch.setattr(journal, "_write_manifest", fail_before_done)
        with pytest.raises(PendingTransactionError):
            journal.publish((entry,), (contents,))
    assert not target.exists()
    assert journal.recover() == ()
    assert journal.recover() == ()
    assert not target.exists()
    assert not list(journal_dir.glob("*.json"))


def test_deletion_preserves_conflicting_destination(tmp_path):
    journal_dir = tmp_path / "journal"
    journal_dir.mkdir()
    target = tmp_path / "definition.json"
    target.write_bytes(b"newer")
    journal = DefinitionJournal(journal_dir, lambda kind, identity: target, lambda path: None)
    entry = JournalEntry("variables", "EXAMPLE", hashlib.sha256(b"original").hexdigest(), None)
    with pytest.raises(PendingTransactionError):
        journal.publish((entry,), (b"original",))
    assert target.read_bytes() == b"newer"
    assert len(journal.recover()) == 1


def test_rollback_before_decision_keeps_existing_previous_copy(tmp_path, monkeypatch):
    from pylizlib.core.os.filesystem.atomic import AtomicFile

    directory = tmp_path / "journal"
    directory.mkdir()
    target = tmp_path / "definition.json"
    target.write_bytes(b"current")
    previous = AtomicFile.previous_path(target)
    previous.write_bytes(b"previous")
    journal = DefinitionJournal(directory, lambda kind, identity: target, lambda path: None)
    entry = JournalEntry("variables", "EXAMPLE", hashlib.sha256(b"current").hexdigest(), None)
    write = journal._write

    def fail_stage(path, data):
        if path.suffix == ".data":
            raise OSError("staging failure")
        write(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(journal, "_write", fail_stage)
        with pytest.raises(PendingTransactionError):
            journal.publish((entry,), (b"current",))
    assert journal.recover() == ()
    assert target.read_bytes() == b"current"
    assert previous.read_bytes() == b"previous"


def test_repository_mode_cleans_previous_file_after_recovery(tmp_path, monkeypatch):
    from pylizlib.core.os.filesystem.atomic import AtomicFile

    directory = tmp_path / "journal"
    directory.mkdir()
    target = tmp_path / "definition.json"
    target.write_bytes(b"old")
    journal = DefinitionJournal(
        directory, lambda kind, identity: target, lambda path: None, retain_previous=False
    )
    entry = JournalEntry(
        "scripts",
        "template.json",
        hashlib.sha256(b"old").hexdigest(),
        hashlib.sha256(b"new").hexdigest(),
    )
    write_manifest = journal._write_manifest

    def fail_before_done(transaction_id, state, entries):
        if state == "done":
            raise OSError("simulated interruption")
        write_manifest(transaction_id, state, entries)

    with monkeypatch.context() as patch:
        patch.setattr(journal, "_write_manifest", fail_before_done)
        with pytest.raises(PendingTransactionError):
            journal.publish((entry,), (b"new",))
    assert target.read_bytes() == b"new"
    assert AtomicFile.previous_path(target).exists()
    assert journal.recover() == ()
    assert not AtomicFile.previous_path(target).exists()
    assert target.read_bytes() == b"new"

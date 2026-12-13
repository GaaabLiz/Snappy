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

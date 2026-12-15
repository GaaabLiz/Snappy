"""Recovery tests use only disposable local Git checkouts."""

import hashlib
from dataclasses import replace

import pytest
from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.git import resolve_git

from snappy.model.script_management.definition_journal import JournalEntry, PendingTransactionError
from snappy.model.script_management.repository_checkout import RepositoryCheckout
from snappy.model.script_management.repository_journal import (
    RepositoryRecoveryError,
    repository_journal,
)
from snappy.model.script_management.repository_operations import RepositoryOperations
from snappy.model.script_management.serialization import serialize_resource
from test.unit.test_script_definitions import REPO


def interrupt_update(operations, monkeypatch):
    before = serialize_resource(REPO)
    after = serialize_resource(replace(REPO, name="Updated"))
    entry = JournalEntry(
        "metadata",
        "repo.json",
        hashlib.sha256(before).hexdigest(),
        hashlib.sha256(after).hexdigest(),
    )
    with operations._locked():
        journal = repository_journal(
            operations.root, operations.identity, operations._check, create=True
        )
        write_manifest = journal._write_manifest

        def fail(transaction_id, state, entries):
            if state == "done":
                raise OSError("simulated interruption")
            write_manifest(transaction_id, state, entries)

        with monkeypatch.context() as patch:
            patch.setattr(journal, "_write_manifest", fail)
            with pytest.raises(PendingTransactionError):
                journal.publish((entry,), (after,))
    return after


def test_listing_recovers_interrupted_update_and_cleans_checkout(tmp_path, monkeypatch):
    service = RepositoryCheckout(tmp_path, resolve_git())
    checkout = service.create(REPO)
    operations = RepositoryOperations(tmp_path, checkout.identity, resolve_git())
    after = interrupt_update(operations, monkeypatch)
    target = checkout.path / "repo.json"
    assert AtomicFile.previous_path(target).exists()
    snapshot = service.list_checkouts()
    assert snapshot.ready[0].content.metadata.name == "Updated"
    assert target.read_bytes() == after
    assert not AtomicFile.previous_path(target).exists()
    assert operations.status().content.metadata.name == "Updated"


def test_conflicting_update_keeps_material_for_recovery(tmp_path, monkeypatch):
    service = RepositoryCheckout(tmp_path, resolve_git())
    checkout = service.create(REPO)
    operations = RepositoryOperations(tmp_path, checkout.identity, resolve_git())
    interrupt_update(operations, monkeypatch)
    external = serialize_resource(replace(REPO, name="External"))
    (checkout.path / "repo.json").write_bytes(external)
    snapshot = service.list_checkouts()
    assert not snapshot.ready
    assert snapshot.issues[0].reason == "invalid"
    with pytest.raises(RepositoryRecoveryError):
        operations.status()
    assert (checkout.path / "repo.json").read_bytes() == external


def test_disconnect_recovers_pending_edit_before_hiding_checkout(tmp_path, monkeypatch):
    service = RepositoryCheckout(tmp_path, resolve_git())
    checkout = service.create(REPO)
    operations = RepositoryOperations(tmp_path, checkout.identity, resolve_git())
    after = interrupt_update(operations, monkeypatch)
    service.disconnect(checkout.identity)
    assert (checkout.path / "repo.json").read_bytes() == after
    assert not AtomicFile.previous_path(checkout.path / "repo.json").exists()
    assert service.list_checkouts().ready == ()

"""Transactional repository edits use isolated Git checkouts."""

from dataclasses import replace

import pytest
from pylizlib.core.os.git import resolve_git

from snappy.model.script_management.definition_journal import (
    DefinitionJournal,
    PendingTransactionError,
)
from snappy.model.script_management.repository_checkout import RepositoryCheckout
from snappy.model.script_management.repository_edits import (
    RepositoryEdit,
    RepositoryEditConflict,
    RepositoryEdits,
)
from snappy.model.script_management.repository_operations import RepositoryOperations
from test.unit.test_script_definitions import CMD, REPO, SCRIPT, VAR


def make_store(tmp_path):
    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    return checkout, RepositoryEdits(
        RepositoryOperations(tmp_path, checkout.identity, resolve_git())
    )


def test_related_definitions_publish_together_and_allow_missing_dependencies(tmp_path):
    checkout, store = make_store(tmp_path)
    metadata = store.snapshot()[0]
    result = store.save(
        (
            RepositoryEdit("repo.json", metadata.revision, replace(REPO, name="Updated")),
            RepositoryEdit("variables/root.json", None, VAR),
            RepositoryEdit("commands/prepare.json", None, CMD),
            RepositoryEdit("scripts/example.json", None, SCRIPT),
        )
    )
    assert len(result) == 4
    inspected = store.inspect()
    assert inspected.content.metadata.name == "Updated"
    assert inspected.files == result
    assert {item.path for item in result} == {
        "repo.json",
        "variables/root.json",
        "commands/prepare.json",
        "scripts/example.json",
    }
    assert not list(checkout.path.rglob("*.previous"))
    command = next(item for item in result if item.path == "commands/prepare.json")
    store.save((RepositoryEdit(command.path, command.revision, None),))
    assert not (checkout.path / command.path).exists()
    assert store.operations.status().content.missing


def test_stale_revision_and_invalid_group_do_not_publish(tmp_path):
    checkout, store = make_store(tmp_path)
    metadata = store.snapshot()[0]
    store.save((RepositoryEdit("repo.json", metadata.revision, replace(REPO, name="Other")),))
    before = (checkout.path / "repo.json").read_bytes()
    with pytest.raises(RepositoryEditConflict):
        store.save((RepositoryEdit("repo.json", metadata.revision, REPO),))
    with pytest.raises(ValueError):
        store.save(
            (
                RepositoryEdit("scripts/one.json", None, SCRIPT),
                RepositoryEdit("scripts/two.json", None, SCRIPT),
            )
        )
    assert (checkout.path / "repo.json").read_bytes() == before
    assert not (checkout.path / "scripts").exists()


def test_interrupted_group_is_recovered_before_next_read(tmp_path, monkeypatch):
    checkout, store = make_store(tmp_path)
    metadata = store.snapshot()[0]
    original_write = DefinitionJournal._write

    def fail_script(self, path, data):
        if path == checkout.path / "scripts" / "example.json":
            raise OSError("simulated interruption")
        return original_write(self, path, data)

    with monkeypatch.context() as patch:
        patch.setattr(DefinitionJournal, "_write", fail_script)
        with pytest.raises(PendingTransactionError):
            store.save(
                (
                    RepositoryEdit("repo.json", metadata.revision, replace(REPO, name="Updated")),
                    RepositoryEdit("scripts/example.json", None, SCRIPT),
                )
            )
    result = store.snapshot()
    assert {item.path for item in result} == {"repo.json", "scripts/example.json"}
    assert next(item for item in result if item.path == "repo.json").definition.name == "Updated"
    assert not list(checkout.path.rglob("*.previous"))


def test_unrelated_concurrent_change_invalidates_reviewed_snapshot(tmp_path):
    checkout, store = make_store(tmp_path)
    original = store.inspect()
    metadata = next(item for item in original.files if item.path == "repo.json")
    store.save((RepositoryEdit("variables/root.json", None, VAR),))
    with pytest.raises(RepositoryEditConflict, match="Repository changed"):
        store.save(
            (RepositoryEdit("repo.json", metadata.revision, replace(REPO, name="Draft")),),
            expected_snapshot=original,
        )
    assert store.inspect().content.metadata.name == REPO.name
    assert (checkout.path / "variables" / "root.json").exists()


def test_template_rejects_incompatible_trigger_but_allows_missing_command(tmp_path):
    from snappy.domain import script_definitions as d

    _, store = make_store(tmp_path)
    allowed = replace(
        SCRIPT,
        nodes=(d.ManualTrigger("start", "Start"), d.RunCommand("run", "Run", command_id="missing")),
    )
    store.save((RepositoryEdit("scripts/template.json", None, allowed),))
    assert store.inspect().content.missing
    record = next(item for item in store.inspect().files if item.path == "scripts/template.json")
    invalid = replace(
        allowed,
        nodes=(
            d.ManualTrigger("start", "Start"),
            d.CreateBackup("backup", "Backup", source=d.TargetSource.EVENT),
        ),
    )
    with pytest.raises(ValueError, match="Invalid template"):
        store.save((RepositoryEdit(record.path, record.revision, invalid),))
    assert store.inspect().content.scripts == (allowed,)

"""Repository sharing creates files together without silently replacing identities."""

from dataclasses import replace

import pytest
from pylizlib.core.os.git import resolve_git

from snappy.domain.script_definitions import Exchange
from snappy.model.script_management.repository_checkout import RepositoryCheckout
from snappy.model.script_management.repository_edits import RepositoryEdits
from snappy.model.script_management.repository_exchange import plan_repository_exchange
from snappy.model.script_management.repository_operations import RepositoryOperations
from test.unit.test_script_definitions import CMD, REPO, VAR


def test_repository_exchange_reuses_identical_and_refuses_different_definitions(tmp_path):
    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    store = RepositoryEdits(RepositoryOperations(tmp_path, checkout.identity, resolve_git()))
    original = store.inspect()
    exchange = Exchange(CMD, variables=(VAR,))
    edits = plan_repository_exchange(exchange, original)
    assert len(edits) == 2
    store.save(edits, expected_snapshot=original)
    updated = store.inspect()
    assert plan_repository_exchange(exchange, updated) == ()
    with pytest.raises(ValueError, match="different definition"):
        plan_repository_exchange(Exchange(replace(CMD, text="changed")), updated)
    assert store.inspect() == updated


def test_repository_import_preview_detects_later_changes(tmp_path):
    from snappy.model.script_management.repository_exchange import verify_repository_snapshot

    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    store = RepositoryEdits(RepositoryOperations(tmp_path, checkout.identity, resolve_git()))
    preview = store.inspect()
    verify_repository_snapshot(store, preview)
    changes = plan_repository_exchange(Exchange(CMD), preview)
    store.save(changes, expected_snapshot=preview)
    with pytest.raises(ValueError, match="changed after the preview"):
        verify_repository_snapshot(store, preview)


@pytest.mark.parametrize("kind", ["script", "command", "variable"])
@pytest.mark.parametrize("include_dependencies", [False, True])
def test_repository_export_modes_publish_valid_separate_files(tmp_path, kind, include_dependencies):
    from snappy.model.script_management.exchange_preparation import prepare_exchange
    from test.unit.test_script_definitions import SCRIPT

    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    store = RepositoryEdits(RepositoryOperations(tmp_path, checkout.identity, resolve_git()))
    snapshot = store.inspect()
    resource = {"script": SCRIPT, "command": CMD, "variable": VAR}[kind]
    exchange = prepare_exchange(resource, (CMD,), (VAR,), include_dependencies=include_dependencies)
    changes = plan_repository_exchange(exchange, snapshot)
    store.save(changes, expected_snapshot=snapshot)
    content = store.inspect().content
    assert len(content.scripts) == int(kind == "script")
    assert len(content.commands) == int(
        kind == "command" or (kind == "script" and include_dependencies)
    )
    assert len(content.variables) == int(kind == "variable" or include_dependencies)
    if content.variables:
        assert content.variables[0].value is None and content.variables[0].history == ()


def test_preview_lists_only_references_absent_after_export(tmp_path):
    from snappy.model.script_management.repository_exchange import missing_exchange_references
    from test.unit.test_script_definitions import SCRIPT

    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    store = RepositoryEdits(RepositoryOperations(tmp_path, checkout.identity, resolve_git()))
    snapshot = store.inspect()
    assert missing_exchange_references(Exchange(SCRIPT), snapshot) == (("command", CMD.id),)
    assert missing_exchange_references(Exchange(SCRIPT, commands=(CMD,)), snapshot) == (
        ("variable", VAR.key),
    )
    assert (
        missing_exchange_references(Exchange(SCRIPT, commands=(CMD,), variables=(VAR,)), snapshot)
        == ()
    )

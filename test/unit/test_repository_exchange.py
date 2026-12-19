"""Repository sharing creates files together without silently replacing identities."""

from dataclasses import replace

import pytest
from pylizlib.core.os.git import resolve_git

from snappy.domain import script_definitions as d
from snappy.domain.script_definitions import Exchange
from snappy.model.script_management.repository_checkout import RepositoryCheckout
from snappy.model.script_management.repository_edits import RepositoryEdits
from snappy.model.script_management.repository_exchange import (
    plan_repository_exchange,
    repository_collision_differences,
    repository_exchange_collisions,
    resolve_repository_exchange,
)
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


def test_repository_copy_collision_remaps_included_command_and_script(tmp_path):
    from test.unit.test_script_definitions import SCRIPT

    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    store = RepositoryEdits(RepositoryOperations(tmp_path, checkout.identity, resolve_git()))
    initial = store.inspect()
    original = replace(CMD, text="echo original")
    store.save(
        plan_repository_exchange(Exchange(SCRIPT, commands=(original,)), initial),
        expected_snapshot=initial,
    )

    incoming = replace(CMD, text="echo copied")
    exchange = Exchange(SCRIPT, commands=(incoming,))
    snapshot = store.inspect()
    collisions = repository_exchange_collisions(exchange, snapshot)
    assert len(collisions) == 1
    assert {name for name, _, _ in repository_collision_differences(collisions[0])} == {"text"}

    reviewed, edits = resolve_repository_exchange(exchange, snapshot, {collisions[0].key: "copy"})
    copied_id = reviewed.commands[0].id
    assert copied_id != CMD.id
    assert reviewed.resource.id != SCRIPT.id
    assert (
        next(node for node in reviewed.resource.nodes if isinstance(node, d.RunCommand)).command_id
        == copied_id
    )
    store.save(edits, expected_snapshot=snapshot)

    content = store.inspect().content
    assert {item.id for item in content.commands} == {CMD.id, copied_id}
    assert (
        next(item for item in content.scripts if item.id == SCRIPT.id).nodes[2].command_id == CMD.id
    )
    copied_script = next(item for item in content.scripts if item.id != SCRIPT.id)
    assert copied_script.nodes[2].command_id == copied_id


def test_repository_copy_collision_remaps_included_variable_reference(tmp_path):
    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    store = RepositoryEdits(RepositoryOperations(tmp_path, checkout.identity, resolve_git()))
    initial = store.inspect()
    original = replace(VAR, description="original")
    store.save(plan_repository_exchange(Exchange(original), initial), expected_snapshot=initial)

    incoming = replace(VAR, description="copy")
    exchange = Exchange(CMD, variables=(incoming,))
    snapshot = store.inspect()
    collisions = repository_exchange_collisions(exchange, snapshot)
    reviewed, edits = resolve_repository_exchange(exchange, snapshot, {collisions[0].key: "copy"})
    copied_key = reviewed.variables[0].key
    assert copied_key != VAR.key
    assert reviewed.resource.variables == (copied_key,)
    store.save(edits, expected_snapshot=snapshot)
    assert {item.key for item in store.inspect().content.variables} == {VAR.key, copied_key}


def test_repository_copy_variable_also_copies_rewired_command_and_script(tmp_path):
    from test.unit.test_script_definitions import SCRIPT

    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    store = RepositoryEdits(RepositoryOperations(tmp_path, checkout.identity, resolve_git()))
    snapshot = store.inspect()
    original_variable = replace(VAR, description="saved")
    store.save(
        plan_repository_exchange(
            Exchange(SCRIPT, commands=(CMD,), variables=(original_variable,)), snapshot
        ),
        expected_snapshot=snapshot,
    )

    exchange = Exchange(SCRIPT, commands=(CMD,), variables=(replace(VAR, description="incoming"),))
    snapshot = store.inspect()
    collision = repository_exchange_collisions(exchange, snapshot)[0]
    reviewed, edits = resolve_repository_exchange(exchange, snapshot, {collision.key: "copy"})
    copied_variable = reviewed.variables[0].key
    copied_command = reviewed.commands[0].id
    copied_script = reviewed.resource.id
    assert copied_variable != VAR.key
    assert copied_command != CMD.id
    assert copied_script != SCRIPT.id
    assert reviewed.commands[0].variables == (copied_variable,)
    assert (
        next(node for node in reviewed.resource.nodes if isinstance(node, d.RunCommand)).command_id
        == copied_command
    )
    store.save(edits, expected_snapshot=snapshot)

    content = store.inspect().content
    assert {item.id for item in content.commands} == {CMD.id, copied_command}
    assert next(item for item in content.commands if item.id == CMD.id).variables == (VAR.key,)
    assert {item.key for item in content.variables} == {VAR.key, copied_variable}
    assert {item.id for item in content.scripts} == {SCRIPT.id, copied_script}
    assert (
        next(item for item in content.scripts if item.id == SCRIPT.id).nodes[2].command_id == CMD.id
    )
    assert (
        next(item for item in content.scripts if item.id == copied_script).nodes[2].command_id
        == copied_command
    )


def test_repository_replace_collision_carries_revision_and_affected_scripts(tmp_path):
    from test.unit.test_script_definitions import SCRIPT

    checkout = RepositoryCheckout(tmp_path, resolve_git()).create(REPO)
    store = RepositoryEdits(RepositoryOperations(tmp_path, checkout.identity, resolve_git()))
    initial = store.inspect()
    original = replace(CMD, text="echo original")
    store.save(
        plan_repository_exchange(Exchange(SCRIPT, commands=(original,)), initial),
        expected_snapshot=initial,
    )

    incoming = replace(CMD, text="echo replacement")
    exchange = Exchange(incoming)
    snapshot = store.inspect()
    collision = repository_exchange_collisions(exchange, snapshot)[0]
    assert collision.impact == (
        f"Command: {CMD.name} ({CMD.id})",
        f"Script: {SCRIPT.name} ({SCRIPT.id})",
    )
    reviewed, edits = resolve_repository_exchange(exchange, snapshot, {collision.key: "replace"})
    assert len(edits) == 1
    assert edits[0].path == collision.path
    assert edits[0].expected_revision == next(
        item.revision for item in snapshot.files if item.path == collision.path
    )
    assert edits[0].definition == reviewed.resource
    store.save(edits, expected_snapshot=snapshot)
    assert (
        next(item for item in store.inspect().content.commands if item.id == CMD.id).text
        == "echo replacement"
    )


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

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_store import (
    DefinitionChange,
    DefinitionRemoval,
    DefinitionStore,
    DefinitionValidationError,
    LocalEnvironment,
    SnapshotConflict,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
VAR = d.Variable("ROOT", d.VariableType.STRING, "Ada", NOW, NOW, value="root")
CMD = d.Command("cmd", "Prepare", "Ada", NOW, NOW, "echo hi", "sh", "/bin/sh", ("ROOT",))
ENV = LocalEnvironment(frozenset({("sh", "/bin/sh")}), {})


def test_removal_of_used_variable_is_blocked(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENV)
    variable, command = store.save_many(tuple(DefinitionChange(x, None) for x in (VAR, CMD)))
    snapshot = store.snapshot()
    with pytest.raises(DefinitionValidationError):
        store.save_many(
            (),
            removals=(DefinitionRemoval(variable.key, variable.revision),),
            expected_snapshot_revision=snapshot.revision,
        )
    assert store.get(variable.key) == variable
    assert store.get(command.key) == command


def test_remove_and_update_are_published_together(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENV)
    variable, command = store.save_many(tuple(DefinitionChange(x, None) for x in (VAR, CMD)))
    snapshot = store.snapshot()
    updated = replace(CMD, variables=())
    store.save_many(
        (DefinitionChange(updated, command.revision),),
        removals=(DefinitionRemoval(variable.key, variable.revision),),
        expected_snapshot_revision=snapshot.revision,
    )
    assert store.get(variable.key) is None
    assert store.get(command.key).definition == updated


def test_removal_rechecks_snapshot_after_preview(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENV)
    variable = store.save(VAR, expected_revision=None)
    snapshot = store.snapshot()
    store.save(replace(VAR, key="OTHER"), expected_revision=None)
    with pytest.raises(SnapshotConflict):
        store.save_many(
            (),
            removals=(DefinitionRemoval(variable.key, variable.revision),),
            expected_snapshot_revision=snapshot.revision,
        )
    assert store.get(variable.key) == variable

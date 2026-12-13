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


def test_process_termination_during_removal_recovers_group(tmp_path):
    import os
    import subprocess
    import sys

    store = DefinitionStore(tmp_path, environment=ENV)
    variable, command = store.save_many(tuple(DefinitionChange(x, None) for x in (VAR, CMD)))
    snapshot = store.snapshot()
    child = r"""
import os, sys
from dataclasses import replace
from pathlib import Path
from datetime import UTC, datetime
from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_store import (
    DefinitionChange, DefinitionKey, DefinitionKind, DefinitionRemoval,
    DefinitionStore, LocalEnvironment)
root = Path(sys.argv[1])
store = DefinitionStore(root, environment=LocalEnvironment(frozenset({("sh", "/bin/sh")}), {}))
key = DefinitionKey(DefinitionKind.VARIABLE, "ROOT")
command_key = DefinitionKey(DefinitionKind.COMMAND, "cmd")
command = store.get(command_key)
original = Path.unlink
def terminate(path, *args, **kwargs):
    result = original(path, *args, **kwargs)
    if path == store._path(key):
        os._exit(73)
    return result
Path.unlink = terminate
store.save_many(
    (DefinitionChange(replace(command.definition, variables=()), sys.argv[3]),),
    removals=(DefinitionRemoval(key, sys.argv[2]),), expected_snapshot_revision=sys.argv[4])
"""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            child,
            str(tmp_path),
            variable.revision,
            command.revision,
            snapshot.revision,
        ],
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        timeout=15,
    )
    assert result.returncode == 73, result.stderr.decode(errors="replace")
    reopened = DefinitionStore(tmp_path, environment=ENV)
    assert reopened.get(variable.key) is None
    assert reopened.get(command.key).definition.variables == ()
    assert not reopened.snapshot().recovery


def test_removing_definition_cleans_previous_value_sidecar(tmp_path):
    from pylizlib.core.os.filesystem.atomic import AtomicFile

    store = DefinitionStore(tmp_path, environment=ENV)
    original = store.save(VAR, expected_revision=None)
    updated = store.save(replace(VAR, value="new"), expected_revision=original.revision)
    previous = AtomicFile.previous_path(store._path(updated.key))
    assert previous.exists()
    snapshot = store.snapshot()
    store.save_many(
        (),
        removals=(DefinitionRemoval(updated.key, updated.revision),),
        expected_snapshot_revision=snapshot.revision,
    )
    assert not previous.exists()

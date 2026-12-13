from dataclasses import replace
from datetime import UTC, datetime

import pytest

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_draft import DefinitionDraft, DefinitionInUse
from snappy.model.script_management.definition_store import (
    DefinitionChange,
    DefinitionStore,
    LocalEnvironment,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
VAR = d.Variable("ROOT", d.VariableType.STRING, "Ada", NOW, NOW, value="root")
CMD = d.Command("cmd", "Prepare", "Ada", NOW, NOW, "echo hi", "sh", "/bin/sh", ("ROOT",))
ENV = LocalEnvironment(frozenset({("sh", "/bin/sh")}), {})


def test_removal_stays_in_draft_until_save(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENV)
    variable, command = store.save_many(tuple(DefinitionChange(x, None) for x in (VAR, CMD)))
    draft = DefinitionDraft(store)
    with pytest.raises(DefinitionInUse):
        draft.remove(variable.key)
    draft.put(replace(CMD, variables=()))
    draft.remove(variable.key)
    assert store.get(variable.key) == variable
    draft.save()
    assert store.get(variable.key) is None
    assert store.get(command.key).definition.variables == ()


def test_remove_command_and_variable_together(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENV)
    variable, command = store.save_many(tuple(DefinitionChange(x, None) for x in (VAR, CMD)))
    draft = DefinitionDraft(store)
    draft.remove(command.key)
    draft.remove(variable.key)
    draft.save()
    assert store.get(command.key) is None
    assert store.get(variable.key) is None

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_draft import (
    AutomationChoiceRequired,
    DefinitionDraft,
)
from snappy.model.script_management.definition_store import (
    DefinitionChange,
    DefinitionStore,
    LocalEnvironment,
    RevisionConflict,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
VAR = d.Variable("ROOT", d.VariableType.STRING, "Ada", NOW, NOW, value="root")
CMD = d.Command("cmd", "Prepare", "Ada", NOW, NOW, "echo hi", "sh", "/bin/sh", ("ROOT",))
SCRIPT = d.Script(
    "job",
    "Job",
    "Ada",
    NOW,
    NOW,
    (d.AutomaticTrigger("auto", "Auto"), d.RunCommand("run", "Run", command_id="cmd")),
    automatic_enabled=True,
)
ENV = LocalEnvironment(frozenset({("sh", "/bin/sh")}), {})


def test_cancel_draft_does_not_publish(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENV)
    draft = DefinitionDraft(store)
    for item in (VAR, CMD, SCRIPT):
        draft.put(item)
    del draft
    assert not store.snapshot().definitions


@pytest.mark.parametrize("disable", [True, False])
def test_command_and_automation_choice_saved_together(tmp_path, disable):
    store = DefinitionStore(tmp_path, environment=ENV)
    variable, command, script = store.save_many(
        tuple(DefinitionChange(item, None) for item in (VAR, CMD, SCRIPT))
    )
    draft = DefinitionDraft(store)
    draft.put(replace(CMD, text="echo changed"))
    with pytest.raises(AutomationChoiceRequired) as exc:
        draft.save()
    assert exc.value.script_ids == ("job",)
    draft.save(disable_automations=disable)
    assert store.get(command.key).definition.text == "echo changed"
    assert store.get(script.key).definition.automatic_enabled is (not disable)
    assert store.get(variable.key).definition == VAR


def test_concurrent_edit_keeps_draft(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENV)
    variable = store.save(VAR, expected_revision=None)
    draft = DefinitionDraft(store)
    draft.put(replace(VAR, value="draft"))
    store.save(replace(VAR, value="other"), expected_revision=variable.revision)
    with pytest.raises(RevisionConflict):
        draft.save()
    assert draft.changes[variable.key].value == "draft"


def test_new_automatic_script_after_preview_requires_review(tmp_path):
    from snappy.model.script_management.definition_store import SnapshotConflict

    store = DefinitionStore(tmp_path, environment=ENV)
    variable, command = store.save_many(tuple(DefinitionChange(item, None) for item in (VAR, CMD)))
    draft = DefinitionDraft(store)
    draft.put(replace(CMD, text="echo changed"))
    store.save(
        SCRIPT,
        expected_revision=None,
        expected_dependencies={variable.key: variable.revision, command.key: command.revision},
    )
    with pytest.raises(SnapshotConflict):
        draft.save()
    assert draft.changes[command.key].text == "echo changed"
    assert store.get(command.key).definition == CMD


def test_discard_new_definition_checks_draft_references(tmp_path):
    from snappy.model.script_management.definition_draft import DefinitionInUse
    from snappy.model.script_management.definition_store import definition_key

    store = DefinitionStore(tmp_path, environment=ENV)
    draft = DefinitionDraft(store)
    draft.put(VAR)
    draft.put(CMD)
    with pytest.raises(DefinitionInUse) as error:
        draft.remove_new(definition_key(VAR))
    assert error.value.dependents == (CMD.id,)
    draft.remove_new(definition_key(CMD))
    draft.remove_new(definition_key(VAR))
    assert not draft.changes
    assert not store.snapshot().definitions


def test_discard_cannot_remove_published_definition(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENV)
    record = store.save(VAR, expected_revision=None)
    draft = DefinitionDraft(store)
    with pytest.raises(ValueError, match="transactional deletion"):
        draft.remove_new(record.key)
    assert store.get(record.key) == record

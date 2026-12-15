from dataclasses import replace
from datetime import UTC, datetime

import pytest

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_draft import DefinitionDraft
from snappy.model.script_management.definition_store import DefinitionStore, RevisionConflict
from snappy.model.script_management.script_editing import ScriptEditingSession

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def new_script():
    return d.Script(
        "job",
        "Job",
        "Ada",
        NOW,
        NOW,
        (
            d.ManualTrigger("play", "Play"),
            d.ReplaceText(
                "edit",
                "Edit",
                target=d.FileTarget(d.FileLocation.LOCAL, "/tmp/file.txt"),
                find="old",
                replacement="new",
            ),
        ),
    )


def test_save_keeps_session_open_and_updates_saved_base(tmp_path):
    store = DefinitionStore(tmp_path)
    editor = ScriptEditingSession(DefinitionDraft(store), new_script())
    assert editor.dirty
    editor.save()
    assert not editor.dirty
    editor.update(name="Changed")
    assert editor.dirty
    editor.save()
    assert not editor.dirty
    assert editor.original.name == "Changed"
    assert store.snapshot().definitions[editor.key].definition.name == "Changed"


def test_nodes_keep_order_and_allow_repeated_display_names(tmp_path):
    editor = ScriptEditingSession(DefinitionDraft(DefinitionStore(tmp_path)), new_script())
    first = d.ManualTrigger("one", "Same")
    second = d.AutomaticTrigger("two", "Same")
    editor.put_node(first)
    editor.put_node(second)
    editor.move_node("two", -1)
    assert [node.id for node in editor.script.nodes] == ["play", "edit", "two", "one"]
    editor.remove_node("one")
    assert [node.id for node in editor.script.nodes] == ["play", "edit", "two"]


def test_concurrent_save_preserves_unsaved_editor(tmp_path):
    store = DefinitionStore(tmp_path)
    original = ScriptEditingSession(DefinitionDraft(store), new_script())
    original.save()
    first = ScriptEditingSession(DefinitionDraft(store), original.script)
    second = ScriptEditingSession(DefinitionDraft(store), original.script)
    first.update(name="First")
    first.save()
    second.update(name="Second")
    with pytest.raises(RevisionConflict):
        second.save()
    assert second.script.name == "Second"
    assert second.dirty
    assert store.snapshot().definitions[second.key].definition == replace(
        original.script, name="First"
    )

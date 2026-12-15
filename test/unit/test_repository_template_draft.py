"""Repository template drafts stay private until explicitly published."""

from dataclasses import replace

from snappy.model.script_management.definition_store import definition_key
from snappy.model.script_management.repository_edits import RepositoryEdit
from snappy.model.script_management.repository_template_draft import RepositoryTemplateDraft
from test.unit.test_repository_edits import make_store
from test.unit.test_script_definitions import SCRIPT, VAR


def test_template_draft_collects_related_edits_without_publishing(tmp_path):
    checkout, store = make_store(tmp_path)
    store.save((RepositoryEdit("scripts/example.json", None, SCRIPT),))
    snapshot = store.inspect()
    draft = RepositoryTemplateDraft(snapshot)
    draft.put(replace(VAR, value=None, history=()))
    updated = replace(SCRIPT, name="Edited template")
    changes = draft.proposed_edits(updated)
    assert len(changes) == 2
    assert store.inspect().content.scripts[0].name == SCRIPT.name
    assert not (checkout.path / "variables").exists()
    store.save(changes)
    published = store.inspect().content
    assert published.scripts[0].name == "Edited template"
    assert published.variables[0].value is None
    assert published.missing  # Missing command references remain valid template input.


def test_template_draft_deletion_retains_original_revision(tmp_path):
    _, store = make_store(tmp_path)
    store.save((RepositoryEdit("variables/root.json", None, VAR),))
    snapshot = store.inspect()
    draft = RepositoryTemplateDraft(snapshot)
    key = definition_key(VAR)
    draft.remove(key)
    changes = draft.proposed_edits(SCRIPT)
    deletion = next(item for item in changes if item.definition is None)
    original = next(item for item in snapshot.files if item.path == "variables/root.json")
    assert deletion.path == original.path and deletion.expected_revision == original.revision

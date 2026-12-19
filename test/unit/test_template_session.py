"""A changed template cannot be saved from an outdated checkout preview."""

from dataclasses import replace

import pytest
from pylizlib.core.os.git import resolve_git

from snappy.model.script_management.definition_draft import DefinitionDraft
from snappy.model.script_management.definition_store import DefinitionStore
from snappy.model.script_management.repository_checkout import RepositoryCheckout
from snappy.model.script_management.repository_edits import RepositoryEdit, RepositoryEdits
from snappy.model.script_management.repository_operations import RepositoryOperations
from snappy.model.script_management.template_session import TemplateScriptSession
from test.unit.test_script_definitions import REPO, SCRIPT


def test_template_save_detects_changed_repository(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    store = DefinitionStore(root)
    checkout = RepositoryCheckout(store.repositories_dir, resolve_git()).create(REPO)
    edits = RepositoryEdits(
        RepositoryOperations(store.repositories_dir, checkout.identity, resolve_git())
    )
    reviewed = edits.inspect()
    session = TemplateScriptSession(DefinitionDraft(store), SCRIPT, edits, reviewed)
    record = next(item for item in reviewed.files if item.path == "repo.json")
    edits.save((RepositoryEdit("repo.json", record.revision, replace(REPO, name="Changed")),))
    with pytest.raises(ValueError, match="Repository changed"):
        session.save()
    assert session.dirty and not store.snapshot().definitions

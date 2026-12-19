"""Imported drafts refuse publication when their source changes."""

from dataclasses import replace

import pytest

from snappy.model.script_management.definition_draft import DefinitionDraft
from snappy.model.script_management.definition_store import DefinitionStore
from snappy.model.script_management.exchange_file import preview_exchange
from snappy.model.script_management.imported_script import ImportedScriptSession
from snappy.model.script_management.serialization import serialize_resource
from test.unit.test_script_definitions import SCRIPT, VAR


def test_changed_source_keeps_imported_draft_unsaved(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    store = DefinitionStore(root)
    path = tmp_path / "script.json"
    path.write_bytes(serialize_resource(SCRIPT))
    preview = preview_exchange(path)
    session = ImportedScriptSession(DefinitionDraft(store), replace(SCRIPT, id="copy"), preview)
    path.write_bytes(serialize_resource(VAR))
    with pytest.raises(ValueError, match="changed after preview"):
        session.save()
    assert session.dirty
    assert not store.snapshot().definitions

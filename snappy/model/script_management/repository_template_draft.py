"""Keep a repository template and its related edits in memory until Save.

This adapts the existing script editor's draft interface to a repository
snapshot. It performs no filesystem I/O and permits missing dependencies in a
template; publication remains the responsibility of ``RepositoryEdits``.
"""

from types import SimpleNamespace

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_draft import DefinitionDraft
from snappy.model.script_management.definition_store import StoredDefinition, definition_key
from snappy.model.script_management.repository_edits import RepositoryEdit, repository_resource_path


class RepositoryTemplateDraft(DefinitionDraft):
    """Adapt a validated repository snapshot to the local draft API."""

    def __init__(self, snapshot):
        self.store = SimpleNamespace(environment=None)
        definitions = {}
        self.paths = {}
        for item in snapshot.files:
            if isinstance(item.definition, d.Repository):
                continue
            key = definition_key(item.definition)
            definitions[key] = StoredDefinition(key, item.definition, item.revision)
            self.paths[key] = item.path
        self.base = SimpleNamespace(definitions=definitions)
        self.changes = {}
        self.removals = {}

    def proposed_edits(self, script: d.Script) -> tuple[RepositoryEdit, ...]:
        """Return changes and removals with original repository revisions."""
        self.put(script)
        result = []
        for key, definition in self.changes.items():
            previous = self.base.definitions.get(key)
            path = self.paths.get(key) or repository_resource_path(key.kind.value, key.identity)
            result.append(RepositoryEdit(path, previous.revision if previous else None, definition))
        for key in self.removals:
            previous = self.base.definitions[key]
            result.append(RepositoryEdit(self.paths[key], previous.revision, None))
        return tuple(result)

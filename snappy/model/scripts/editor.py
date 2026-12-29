"""Coordinate editor drafts, validation and publication without widget dependencies."""

from collections.abc import Callable, Iterable
from datetime import datetime, timezone

from snappy.core.scripts import domain as d
from snappy.core.scripts.definitions.draft import DefinitionDraft
from snappy.core.scripts.dependencies import analyze_dependencies
from snappy.core.scripts.editing.session import ScriptEditingSession
from snappy.core.scripts.repositories.templates import RepositoryTemplateDraft
from snappy.core.scripts.validation import find_editor_problems, validate_template


def publish_definitions(
    draft: DefinitionDraft, checks: Iterable[Callable], *, disable_automations: bool | None = None
):
    """Repeat import checks on every publication attempt, including confirmation retries."""
    for check in checks:
        check()
    return draft.save(disable_automations=disable_automations)


class ScriptEditorModel:
    def __init__(self, session: ScriptEditingSession):
        self.session = session

    def problems(self, resources):
        environment = self.session.draft.environment
        return find_editor_problems(
            self.session.script,
            commands=tuple(item for item in resources if isinstance(item, d.Command)),
            variables=tuple(item for item in resources if isinstance(item, d.Variable)),
            available_shells=environment.shell_profiles if environment is not None else None,
            available_catalogues=environment.catalogues if environment is not None else None,
        )

    def dependencies(self):
        resources = self.session.draft.resources().values()
        commands = tuple(item for item in resources if isinstance(item, d.Command))
        variables = tuple(item for item in resources if isinstance(item, d.Variable))
        return analyze_dependencies(self.session.script, (), (), commands, variables)

    def publish(self, *, disable_automations: bool | None = None):
        if disable_automations is None:
            self.session.update(modified_at=datetime.now(timezone.utc))
        return self.session.save(disable_automations=disable_automations)

    def template_changes(self):
        self.session.update(modified_at=datetime.now(timezone.utc))
        validate_template(self.session.script)
        if not isinstance(self.session.draft, RepositoryTemplateDraft):
            raise TypeError("Repository template drafts are required")
        return self.session.draft.proposed_edits(self.session.script)

    def accept_template(self, snapshot):
        script = next(
            item.definition
            for item in snapshot.files
            if isinstance(item.definition, d.Script)
            and item.definition.id == self.session.script.id
        )
        self.session = ScriptEditingSession(RepositoryTemplateDraft(snapshot), script)

"""Select templates and prepare independent editor sessions."""

import getpass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.core.scripts import domain as d
from snappy.core.scripts.definitions.draft import DefinitionDraft
from snappy.core.scripts.definitions.store import (
    DefinitionKey,
    DefinitionKind,
)
from snappy.core.scripts.editing.remapping import MixedCataloguesError, remap_template_snapshots
from snappy.core.scripts.editing.session import ScriptEditingSession
from snappy.core.scripts.editing.template_copy import copy_template
from snappy.core.scripts.editing.templates import TemplateScriptSession
from snappy.core.scripts.repositories.checkout import RepositoryCheckout
from snappy.core.scripts.repositories.edits import RepositoryEdits
from snappy.core.scripts.repositories.operations import RepositoryOperations
from snappy.view.common.dialogs import (
    choose_item,
    show_message,
)
from snappy.view.scripts.definitions.dependencies import DependencyReviewDialog


class EditorController:
    def __init__(self, store, view, *, submit, show_editor):
        self.store = store
        self.view = view
        self.submit = submit
        self.show_editor = show_editor

    def create(self):
        now = datetime.now(timezone.utc)
        script = d.Script(
            uuid4().hex,
            "",
            getpass.getuser(),
            now,
            now,
            (),
            automatic_enabled=True,
            working_directory=app_settings.get(AppSettings.script_default_working_directory),
        )
        self._open_editor(script)

    def edit(self, script_id):
        def make():
            draft = DefinitionDraft(self.store)
            record = draft.base.definitions.get(DefinitionKey(DefinitionKind.SCRIPT, script_id))
            if record is None:
                raise ValueError(tr("The script is no longer available."))
            if not isinstance(record.definition, d.Script):
                raise TypeError("The selected definition is not a script")
            return ScriptEditingSession(draft, record.definition)

        self.submit(make, self.show_editor)

    def create_from_template(self):
        """Select a reviewed template and open an independent local draft."""

        root = self.store.repositories_dir

        def choose_repository(listing):
            entries = listing.ready
            if not entries:
                message = (
                    tr(
                        "The connected repositories are unavailable or busy. "
                        "Check Manage repositories and try again."
                    )
                    if listing.issues
                    else tr(
                        "Connect a repository in Manage repositories before importing a script."
                    )
                )
                show_message(self.view, tr("From repository"), message)
                return
            labels = [f"{item.content.metadata.name} — {item.identity}" for item in entries]
            selected = choose_item(self.view, tr("Select repository"), labels)
            if selected is None:
                return
            identity = entries[labels.index(selected)].identity
            edits = RepositoryEdits(RepositoryOperations(root, identity, Path("git")))

            def choose_template(result):
                snapshot, draft = result
                records = [item for item in snapshot.files if isinstance(item.definition, d.Script)]
                if not records:
                    show_message(
                        self.view, tr("From repository"), tr("No script templates available.")
                    )
                    return
                names = [f"{item.definition.name} — {item.definition.id}" for item in records]
                choice = choose_item(self.view, tr("Select template"), names)
                if choice is None:
                    return
                record = records[names.index(choice)]
                script = copy_template(record.definition, identity, record.revision)
                script = self._remap_template_snapshots(script)
                if script is None:
                    return
                review = DependencyReviewDialog(
                    self.view,
                    script,
                    draft,
                    commands=snapshot.content.commands,
                    variables=snapshot.content.variables,
                )
                if review.exec():
                    self.show_editor(TemplateScriptSession(draft, review.resource, edits, snapshot))

            self.submit(lambda: (edits.inspect(), DefinitionDraft(self.store)), choose_template)

        self.submit(
            lambda: RepositoryCheckout(root, Path("git")).list_checkouts(), choose_repository
        )

    def _remap_template_snapshots(self, script):
        def choose_snapshot(node, snapshot, pairs, options):
            if not pairs:
                show_message(
                    self.view,
                    tr("From repository"),
                    tr("No snapshot is available to replace the missing snapshot.")
                    + "\n"
                    + node.name
                    + ": "
                    + snapshot,
                )
                return None
            labels = [
                f"{options[pair].name if pair in options else pair[1]} — {pair[1]} ({pair[0]})"
                for pair in pairs
            ]
            title = (
                tr("Select a replacement for the missing snapshot") + f" — {node.name}: {snapshot}"
            )
            choice = choose_item(self.view, title, labels)
            if choice is None:
                return None
            return pairs[labels.index(choice)]

        def choose_folder(node, folders):
            if not folders:
                show_message(
                    self.view,
                    tr("From repository"),
                    tr("The replacement snapshot has no selectable folders.") + "\n" + node.name,
                )
                return None
            labels = [f"{path} — {key}" for key, path in folders]
            folder = choose_item(
                self.view, tr("Select a folder in the replacement snapshot"), labels
            )
            if folder is None:
                return None
            return folders[labels.index(folder)][0]

        try:
            return remap_template_snapshots(
                script, self.store.environment, choose_snapshot, choose_folder
            )
        except MixedCataloguesError:
            show_message(
                self.view,
                tr("From repository"),
                tr("The replacement snapshots must belong to one catalogue."),
            )
            return None

    def _open_editor(self, script):
        self.submit(
            lambda: ScriptEditingSession(DefinitionDraft(self.store), script), self.show_editor
        )

"""Review file and repository exchanges with the user."""

from dataclasses import fields, replace
from pathlib import Path
from uuid import uuid4

from PySide6.QtWidgets import QFileDialog

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.core.scripts import domain as d
from snappy.core.scripts.definitions.draft import DefinitionDraft
from snappy.core.scripts.definitions.store import (
    DefinitionKey,
    DefinitionKind,
    definition_key,
)
from snappy.core.scripts.exchange.definitions import copy_local_definition, definition_impact
from snappy.core.scripts.exchange.files import (
    export_exchange,
    preview_exchange,
    target_revision,
    verify_exchange_preview,
)
from snappy.core.scripts.exchange.importing import ImportedScriptSession
from snappy.core.scripts.repositories.checkout import RepositoryCheckout
from snappy.core.scripts.repositories.edits import RepositoryEdits
from snappy.core.scripts.repositories.exchange import (
    missing_exchange_references,
    repository_collision_differences,
    repository_exchange_collisions,
    resolve_repository_exchange,
    verify_repository_snapshot,
)
from snappy.core.scripts.repositories.operations import RepositoryOperations
from snappy.view.common.dialogs import (
    choose_detailed_item,
    choose_item,
    confirm,
    show_message,
)
from snappy.view.common.script_errors import describe_script_error
from snappy.view.scripts.definitions.dependencies import DependencyReviewDialog
from snappy.view.scripts.definitions.exchange import ExchangeOptionsDialog


def _definition_difference_lines(current, incoming):
    """Show every changed field while keeping long command text readable."""
    result = []
    for field in fields(current):
        before, after = getattr(current, field.name), getattr(incoming, field.name)
        if before == after:
            continue
        before, after = repr(before), repr(after)
        if len(before) > 180:
            before = before[:177] + "..."
        if len(after) > 180:
            after = after[:177] + "..."
        result.append(f"{field.name}: {before} → {after}")
    return tuple(result)


def _local_definition_impact(resource, resources):
    """List saved commands and scripts that keep referring to a replaced key."""
    affected, scripts = definition_impact(resource, resources)
    result = [f"Command: {item.name} ({item.id})" for item in affected]
    for script in scripts:
        status = (
            tr("automatic starts enabled")
            if script.automatic_enabled
            else tr("automatic starts disabled")
        )
        result.append(f"Script: {script.name} ({script.id}; {status})")
    return tuple(result)


class ExchangeController:
    def __init__(self, store, view, *, submit, show_editor):
        self.store = store
        self.view = view
        self.submit = submit
        self.show_editor = show_editor

    def import_script(self):
        """Review a JSON script and its dependencies in an unpublished draft."""
        filename, _ = QFileDialog.getOpenFileName(self.view, tr("Import JSON"), "", "JSON (*.json)")
        if not filename:
            return

        def read():
            preview = preview_exchange(Path(filename))
            if not isinstance(preview.exchange.resource, d.Script):
                raise ValueError(tr("Select a script JSON file."))
            return preview, DefinitionDraft(self.store)

        def review(result):
            preview, draft = result
            exchange = preview.exchange
            script = replace(exchange.resource, automatic_enabled=False)
            summary = f"{tr('Source:')} {preview.path}\n{tr('Script:')} {script.name}"
            if not confirm(self.view, tr("Import JSON"), summary):
                return
            if DefinitionKey(DefinitionKind.SCRIPT, script.id) in draft.base.definitions:
                if not confirm(
                    self.view,
                    tr("Import JSON"),
                    tr("A script with this identity exists. Import a separate copy?"),
                ):
                    return
                script = replace(script, id=uuid4().hex)
            dialog = DependencyReviewDialog(
                self.view, script, draft, commands=exchange.commands, variables=exchange.variables
            )
            if not dialog.exec():
                return
            self.show_editor(ImportedScriptSession(draft, dialog.resource, preview))

        self.submit(
            read,
            review,
            on_error=lambda error: show_message(
                self.view, tr("Could not import script"), describe_script_error(error)
            ),
        )

    def export_script(self, script_id):
        """Review a script and write its selected sharing data as JSON."""
        self.export_definition(DefinitionKey(DefinitionKind.SCRIPT, script_id), self.view)

    def export_definition(self, key, parent):
        """Export the published definition selected in any resource list."""

        def show(snapshot):
            record = snapshot.definitions.get(key)
            if record is None:
                raise ValueError(tr("The selected definition is no longer available."))
            resources = tuple(item.definition for item in snapshot.definitions.values())
            commands = tuple(item for item in resources if isinstance(item, d.Command))
            variables = tuple(item for item in resources if isinstance(item, d.Variable))
            dialog = ExchangeOptionsDialog(parent, record.definition, commands, variables)
            if not dialog.exec():
                return
            exchange = dialog.exchange()
            destinations = [tr("JSON file"), tr("Repository")]
            destination = choose_item(parent, tr("Export destination"), destinations)
            if destination is None:
                return
            if destination == destinations[1]:
                self._export_to_repository(parent, exchange, snapshot)
                return
            filename, _ = QFileDialog.getSaveFileName(
                parent,
                tr("Export JSON"),
                "",
                "JSON (*.json)",
                options=QFileDialog.Option.DontConfirmOverwrite,
            )
            if not filename:
                return

            path = Path(filename)

            def confirm_destination(revision):
                if revision is not None and not confirm(
                    parent, tr("Export JSON"), tr("Replace the existing file?")
                ):
                    return

                def write():
                    if self.store.snapshot().revision != snapshot.revision:
                        raise ValueError(tr("Definitions changed after the preview."))
                    export_exchange(
                        path,
                        exchange,
                        self.store.repositories_dir,
                        replace=revision is not None,
                        expected_revision=revision,
                    )

                self.submit(
                    write,
                    lambda _: show_message(parent, tr("Export JSON"), tr("Export completed.")),
                )

            self.submit(lambda: target_revision(path), confirm_destination)

        self.submit(self.store.snapshot, show)

    def _export_to_repository(self, parent, exchange, source_snapshot):
        """Review destination files before one transaction; never commit or push."""

        from pylizlib.core.os.git import resolve_git

        root = self.store.repositories_dir
        configured_git = app_settings.get(AppSettings.script_git_path)

        def choose(listing):
            if not listing.ready:
                show_message(parent, tr("Repository"), tr("No repositories available."))
                return
            labels = [f"{item.content.metadata.name} — {item.identity}" for item in listing.ready]
            selection = choose_item(parent, tr("Select repository"), labels)
            if selection is None:
                return
            identity = listing.ready[labels.index(selection)].identity

            def inspect():
                git = resolve_git(configured_git)
                operations = RepositoryOperations(root, identity, git)
                status = operations.status()
                edits = RepositoryEdits(operations)
                snapshot = edits.inspect()
                collisions = repository_exchange_collisions(exchange, snapshot)
                return status, edits, snapshot, collisions

            def confirm_plan(result):
                status, edits, snapshot, collisions = result
                choices = [tr("Cancel"), tr("Create copy"), tr("Replace")]

                def review_collision(index, resolutions):
                    if index < len(collisions):
                        collision = collisions[index]
                        changes = repository_collision_differences(collision)

                        def display(value):
                            value = str(value)
                            return value if len(value) <= 180 else value[:177] + "..."

                        message = (
                            f"{tr('Identity:')} "
                            f"{collision.key.kind.value}/{collision.key.identity}\n"
                            f"{tr('Repository file:')} {collision.path}\n\n"
                            f"{tr('Current and incoming values:')}\n"
                        )
                        message += "\n".join(
                            f"{name}: {display(current)} → {display(incoming)}"
                            for name, current, incoming in changes
                        )
                        message += "\n\n" + tr(
                            "Create copy assigns a new identity and updates references "
                            "included in this export."
                        )
                        choice = choose_detailed_item(
                            parent, tr("Review repository definition"), message, choices
                        )
                        if choice is None or choice == choices[0]:
                            return
                        if choice == choices[2]:
                            impact = (
                                "\n".join(collision.impact)
                                if collision.impact
                                else tr("No saved commands or scripts reference this identity.")
                            )
                            replacement = (
                                tr("Replace the saved definition at this identity?")
                                + "\n\n"
                                + message
                                + "\n\n"
                                + tr("Existing resources that keep this identity:")
                                + "\n"
                                + impact
                            )
                            if not confirm(parent, tr("Confirm replacement"), replacement):
                                return
                            resolutions[collision.key] = "replace"
                        else:
                            resolutions[collision.key] = "copy"
                        review_collision(index + 1, resolutions)
                        return

                    reviewed, changes = resolve_repository_exchange(exchange, snapshot, resolutions)
                    if not changes:
                        show_message(
                            parent, tr("Repository"), tr("Definitions are already present.")
                        )
                        return
                    message = tr("Branch:") + " " + (status.branch or "—") + "\n\n"
                    message += tr("Files to add or replace:") + "\n"
                    for item in changes:
                        definition = item.definition
                        key = definition_key(definition)
                        operation = (
                            tr("Replace") if item.expected_revision is not None else tr("Add")
                        )
                        message += f"{item.path} — {operation} {key.kind.value}/{key.identity}\n"
                    missing = missing_exchange_references(reviewed, snapshot)
                    if missing:
                        message += "\n" + tr("Missing references:") + "\n"
                        message += "\n".join(
                            f"{tr('Command') if kind == 'command' else tr('Variable')}: {identity}"
                            for kind, identity in missing
                        )
                    if not confirm(parent, tr("Export to repository"), message):
                        return

                    def publish():
                        if self.store.snapshot().revision != source_snapshot.revision:
                            raise ValueError(tr("Definitions changed after the preview."))
                        if edits.operations.status().branch != status.branch:
                            raise ValueError(tr("Repository branch changed after the preview."))
                        edits.save(changes, expected_snapshot=snapshot)

                    self.submit(
                        publish,
                        lambda _: show_message(parent, tr("Repository"), tr("Export completed.")),
                    )

                review_collision(0, {})

            self.submit(inspect, confirm_plan)

        self.submit(lambda: RepositoryCheckout(root, Path("git")).list_checkouts(), choose)

    def import_definition(self, manager):
        """Select a file or repository definition and review it in a private draft."""
        origins = [tr("JSON file"), tr("Repository")]
        choice = choose_item(manager, tr("Import source"), origins)
        if choice is None:
            return

        if choice == origins[0]:
            filename, _ = QFileDialog.getOpenFileName(
                manager, tr("Import JSON"), "", "JSON (*.json)"
            )
            if not filename:
                return

            def review_file(preview):
                self.review_imported_definition(
                    manager,
                    preview.exchange,
                    lambda: verify_exchange_preview(preview),
                    str(preview.path),
                )

            self.submit(
                lambda: preview_exchange(Path(filename)),
                review_file,
                on_error=lambda error: manager.show_error(describe_script_error(error)),
            )
            return
        root = self.store.repositories_dir

        def choose_repository(listing):
            if not listing.ready:
                manager.show_error(tr("No repositories available."))
                return
            labels = [f"{item.content.metadata.name} — {item.identity}" for item in listing.ready]
            selected = choose_item(manager, tr("Select repository"), labels)
            if selected is None:
                return
            identity = listing.ready[labels.index(selected)].identity
            edits = RepositoryEdits(RepositoryOperations(root, identity, Path("git")))

            def choose_definition(snapshot):
                kind = d.Variable if manager.kind is DefinitionKind.VARIABLE else d.Command
                records = [item for item in snapshot.files if isinstance(item.definition, kind)]
                if not records:
                    manager.show_error(tr("No definitions available."))
                    return
                labels = [
                    item.definition.key
                    if isinstance(item.definition, d.Variable)
                    else f"{item.definition.name} — {item.definition.id}"
                    for item in records
                ]
                selected = choose_item(manager, tr("Select definition"), labels)
                if selected is None:
                    return
                resource = records[labels.index(selected)].definition
                exchange = d.Exchange(
                    resource,
                    variables=snapshot.content.variables if isinstance(resource, d.Command) else (),
                )
                self.review_imported_definition(
                    manager,
                    exchange,
                    lambda: verify_repository_snapshot(edits, snapshot),
                    f"{snapshot.content.metadata.name} — {identity}",
                )

            self.submit(
                edits.inspect,
                choose_definition,
                on_error=lambda e: manager.show_error(describe_script_error(e)),
            )

        self.submit(
            lambda: RepositoryCheckout(root, Path("git")).list_checkouts(),
            choose_repository,
            on_error=lambda e: manager.show_error(describe_script_error(e)),
        )

    def review_imported_definition(self, manager, exchange, check, origin=""):
        resource = exchange.resource
        expected = d.Variable if manager.kind is DefinitionKind.VARIABLE else d.Command
        if not isinstance(resource, expected):
            manager.show_error(tr("The file contains a different definition type."))
            return
        resources = manager._resources()
        key = definition_key(resource)
        current = resources.get(key)
        if current is not None:
            differences = _definition_difference_lines(current, resource)
            if not differences:
                manager.show_error(tr("This definition is already present with the same content."))
                return
            details = (
                f"{tr('Identity:')} {key.kind.value}/{key.identity}\n\n"
                f"{tr('Current and imported values:')}\n" + "\n".join(differences)
            )
            choices = [tr("Cancel"), tr("Create copy"), tr("Replace")]
            choice = choose_detailed_item(
                manager, tr("Review imported definition"), details, choices
            )
            if choice is None or choice == choices[0]:
                return
            if choice == choices[1]:
                resource = copy_local_definition(resource, resources)
            else:
                affected = _local_definition_impact(current, resources)
                impact = (
                    "\n".join(affected)
                    if affected
                    else tr("No saved commands or scripts reference this identity.")
                )
                message = (
                    tr("Replace the local definition at this identity?")
                    + "\n\n"
                    + details
                    + "\n\n"
                    + tr("Existing resources that keep this identity:")
                    + "\n"
                    + impact
                )
                if not confirm(manager, tr("Confirm replacement"), message):
                    return
        label = resource.key if isinstance(resource, d.Variable) else resource.name
        summary = f"{tr('Source:')} {origin}\n{tr('Definition:')} {label}"
        if not confirm(manager, tr("Import"), summary):
            return
        pending = []
        editor = manager._editor(resource, add_variable_draft=pending.append)
        if not editor.exec():
            return
        result = (
            editor.get_variable() if isinstance(resource, d.Variable) else editor.get_definition()
        )
        previous = dict(manager.draft.changes)
        previous_removals = dict(manager.draft.removals)
        for item in pending:
            manager.draft.put(item)
        if isinstance(result, d.Command):
            review_dialog = DependencyReviewDialog(
                manager, result, manager.draft, variables=exchange.variables
            )
            if not review_dialog.exec():
                manager.draft.changes = previous
                manager.draft.removals = previous_removals
                return
            result = review_dialog.resource
        manager.draft.put(result)
        manager.import_checks.append(check)
        manager.apply_change(previous, previous_removals)

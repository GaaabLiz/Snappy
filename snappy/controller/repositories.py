"""Connect the Fluent repository manager to background checkout operations."""

import getpass
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from pylizlib.core.os.git import GitUnavailableError, resolve_git
from PySide6.QtCore import QObject

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.domain import script_definitions as definitions
from snappy.domain.script_definitions import Repository
from snappy.model.script_management.definition_store import definition_key
from snappy.model.script_management.dependencies import usages
from snappy.model.script_management.repository_checkout import (
    CreatedCheckout,
    RemoteRepositoryHasNoDefaultBranchError,
    RemoteRepositoryNotInitializedError,
    RepositoryCheckout,
)
from snappy.model.script_management.repository_edits import (
    RepositoryEdit,
    RepositoryEdits,
    repository_resource_path,
)
from snappy.model.script_management.repository_operations import (
    RepositoryConflictError,
    RepositoryOperationError,
    RepositoryOperations,
    RepositoryPushStatusError,
    RepositoryPushUncertainError,
)
from snappy.model.script_management.repository_template_draft import RepositoryTemplateDraft
from snappy.model.script_management.script_editing import ScriptEditingSession
from snappy.view.command_definition_editor import CommandDefinitionEditor
from snappy.view.common.dialogs import confirm
from snappy.view.common.script_errors import describe_script_error
from snappy.view.repository_manager import (
    RepositoryDetailsDialog,
    RepositoryInputDialog,
    RepositoryManagerWindow,
    RepositoryMetadataDialog,
    RepositoryRemoteDialog,
    RepositoryRemovalDialog,
)
from snappy.view.repository_template_editor import RepositoryTemplateEditor
from snappy.view.variable_definition_editor import VariableDefinitionEditor


class RepositoryManagerController(QObject):
    """Keep the dialog responsive while each request runs in a worker.

    ``submit`` schedules a callable and transfers the result to the GUI thread.
    ``track`` informs the workspace so application close waits for Git work.
    """

    def __init__(self, parent, root: Path, submit, track, *, action_catalogues=()):
        super().__init__(parent)
        self.root = root
        self.submit = submit
        self.track = track
        self.action_catalogues = action_catalogues
        self.view = RepositoryManagerWindow(parent)
        self.view.destroyed.connect(self.deleteLater)
        self.view.create_requested.connect(lambda: self._add(False))
        self.view.clone_requested.connect(lambda: self._add(True))
        self.view.refresh_requested.connect(self.refresh)
        self.view.sync_requested.connect(self.synchronize)
        self.view.disconnect_requested.connect(self.disconnect)
        self.view.remove_requested.connect(self.preview_removal)
        self.view.details_requested.connect(self.details)
        self.view.remote_requested.connect(self.configure_remote)

    def open(self):
        """Show the repository workspace and load its validated checkout list."""
        self.refresh()
        self.view.show()
        self.view.raise_()
        self.view.activateWindow()

    def _run(self, work, *, display=None, on_error=None, on_finish=None):
        if self.view.busy:
            return
        self.view.set_busy(True)
        self.view.show_error("")
        self.track(1)

        finished = False

        def finish():
            nonlocal finished
            if not finished:
                finished = True
                self.track(-1)
                self.view.set_busy(False)
                if on_finish is not None:
                    on_finish()

        def completed(result):
            finish()
            (display or self.view.show_checkouts)(result)

        def failed(error):
            finish()
            (on_error or self._error)(error)

        try:
            self.submit(work, completed, on_error=failed, finally_call=finish)
        except Exception:
            finish()
            raise

    def _error(self, error):
        if isinstance(error, RepositoryPushUncertainError):
            self.view.show_error(tr("Push not confirmed. Check the remote before retrying."))
        elif isinstance(error, RepositoryPushStatusError):
            self.view.show_error(
                tr("Push completed, but the repository status could not be refreshed.")
            )
        elif isinstance(error, RemoteRepositoryNotInitializedError):
            self.view.show_error(tr("The remote is not empty and has no Snappy repo.json file."))
        elif isinstance(error, RemoteRepositoryHasNoDefaultBranchError):
            self.view.show_error(tr("The remote has branches but no default branch."))
        elif isinstance(error, GitUnavailableError):
            self.view.show_error(tr("Git is unavailable."))
        else:
            self.view.show_error(tr("Repository operation failed: {error}", error=str(error)))

    def refresh(self):
        """Refresh local rows and upstream summaries in the background."""
        configured_git = app_settings.get(AppSettings.script_git_path)

        def work():
            listing = RepositoryCheckout(self.root, Path("git")).list_checkouts()
            statuses, conflicts = {}, {}
            try:
                git = resolve_git(configured_git)
            except GitUnavailableError:
                return listing, statuses, conflicts
            for entry in (
                *listing.ready,
                *(issue for issue in listing.issues if issue.reason == "invalid"),
            ):
                try:
                    statuses[entry.identity] = RepositoryOperations(
                        self.root, entry.identity, git
                    ).overview()
                except RepositoryConflictError:
                    conflicts[entry.identity] = (
                        entry.content.metadata.name
                        if isinstance(entry, CreatedCheckout)
                        else str(self.root / entry.identity)
                    )
                except (RepositoryOperationError, OSError, ValueError):
                    continue
            return listing, statuses, conflicts

        self._run(work, display=lambda result: self.view.show_checkouts(*result))

    def _add(self, clone):
        dialog = RepositoryInputDialog(self.view, clone=clone)
        if not dialog.exec():
            return
        name = dialog.name.text().strip()
        description = dialog.description.text().strip()
        remote = dialog.remote.text().strip()
        configured_git = app_settings.get(AppSettings.script_git_path)
        now = datetime.now(timezone.utc)

        def work():
            service = RepositoryCheckout(self.root, resolve_git(configured_git))
            checkout = (
                service.clone(remote, name=name or None, description=description)
                if clone or remote
                else service.create(Repository(name, now, now, description))
            )
            status = RepositoryOperations(self.root, checkout.identity, service.git).overview()
            return service.list_checkouts(), checkout.identity, status

        def display(result):
            checkouts, identity, status = result
            self.view.show_checkouts(checkouts)
            self.view.select_checkout(identity)
            self.view.show_status(identity, status)

        self._run(work, display=display)

    def details(self, identity):
        def work():
            operations = RepositoryOperations(self.root, identity, Path("git"))
            return RepositoryEdits(operations).inspect()

        self._run(work, display=lambda snapshot: self._show_details(identity, snapshot))

    def _show_details(self, identity, snapshot):
        entry = CreatedCheckout(identity, self.root / identity, snapshot.content)
        details = RepositoryDetailsDialog(self.view, entry, snapshot)
        details.metadata_requested.connect(lambda: self._edit_metadata(identity, details))
        details.add_resource_requested.connect(
            lambda kind: self._edit_resource(identity, details, kind, None)
        )
        details.edit_resource_requested.connect(
            lambda path: self._edit_resource(identity, details, path.split("/", 1)[0], path)
        )
        details.remove_resource_requested.connect(
            lambda path: self._remove_resource(identity, details, path)
        )
        details.exec()
        details.deleteLater()

    def _edit_metadata(self, identity, details):
        if self.view.busy:
            return
        metadata = details.snapshot.content.metadata
        dialog = RepositoryMetadataDialog(details, metadata)

        def edit():
            if not dialog.exec():
                return
            updated = replace(
                metadata,
                name=dialog.name.text().strip(),
                description=dialog.description.text().strip(),
                modified_at=datetime.now(timezone.utc),
            )
            record = next(item for item in details.snapshot.files if item.path == "repo.json")

            def retry(message):
                dialog.show_error(message)
                edit()

            self._save_details(
                identity,
                details,
                (RepositoryEdit("repo.json", record.revision, updated),),
                on_failure=retry,
            )

        edit()

    def _save_details(self, identity, details, changes, *, on_failure=None, on_success=None):
        if self.view.busy:
            return
        details.show_error("")
        details.set_busy(True)
        expected_snapshot = details.snapshot

        def work():
            operations = RepositoryOperations(self.root, identity, Path("git"))
            edits = RepositoryEdits(operations)
            edits.save(tuple(changes), expected_snapshot=expected_snapshot)
            try:
                return edits.inspect(), RepositoryCheckout(self.root, Path("git")).list_checkouts()
            except Exception:
                raise RuntimeError(
                    "Changes were saved, but the repository could not be refreshed. "
                    "Reload it before making further changes."
                ) from None

        def display(result):
            snapshot, listing = result
            details.set_snapshot(
                CreatedCheckout(identity, self.root / identity, snapshot.content), snapshot
            )
            status = self.view.status_by_identity.get(identity)
            if status is not None:
                self.view.status_by_identity[identity] = replace(status, modified=True)
            self.view.show_checkouts(listing)
            if on_success is not None:
                on_success(snapshot)

        def error(failure):
            message = tr(
                "Repository operation failed: {error}",
                error=describe_script_error(
                    failure,
                    resources=(
                        change.definition for change in changes if change.definition is not None
                    ),
                ),
            )
            details.show_error(message)
            if on_failure is not None:
                on_failure(message)

        try:
            self._run(
                work, display=display, on_error=error, on_finish=lambda: details.set_busy(False)
            )
        except Exception:
            details.set_busy(False)
            raise

    @staticmethod
    def _resource_path(kind, identity):
        return repository_resource_path(kind, identity)

    def _edit_resource(self, identity, details, kind, path):
        if self.view.busy:
            return
        if kind == "scripts":
            self._edit_template(identity, details, path)
            return
        if kind not in {"variables", "commands"}:
            return
        records = details.snapshot.files
        record = next((item for item in records if item.path == path), None) if path else None
        if path and record is None:
            details.show_error(tr("The selected definition is no longer available."))
            return
        original = record.definition if record else None
        pending = []
        existing_keys = {
            item.definition.key
            for item in records
            if isinstance(item.definition, definitions.Variable)
        }

        def add_variable(variable):
            if variable.key in existing_keys or any(item.key == variable.key for item in pending):
                raise ValueError(tr("A definition with this identity already exists."))
            pending.append(variable)

        if kind == "variables":
            if original is not None and not isinstance(original, definitions.Variable):
                raise TypeError("The selected repository resource is not a variable")
            dialog = VariableDefinitionEditor(details, original, shareable=True)
        else:
            if original is not None and not isinstance(original, definitions.Command):
                raise TypeError("The selected repository resource is not a command")
            variables = tuple(
                item.definition
                for item in records
                if isinstance(item.definition, definitions.Variable)
            )
            dialog = CommandDefinitionEditor(
                details, variables, original, add_variable_draft=add_variable, shareable=True
            )

        def edit():
            while dialog.exec():
                if isinstance(dialog, VariableDefinitionEditor):
                    resource = dialog.get_variable()
                else:
                    resource = dialog.get_definition()
                resource_key = definition_key(resource)
                resource_id = resource_key.identity
                existing_resource_keys = {
                    definition_key(item.definition)
                    for item in records
                    if isinstance(
                        item.definition,
                        (definitions.Variable, definitions.Command, definitions.Script),
                    )
                }
                if record is None and resource_key in existing_resource_keys:
                    dialog.show_error(tr("A definition with this identity already exists."))
                    continue
                changes = [
                    RepositoryEdit(self._resource_path("variables", variable.key), None, variable)
                    for variable in pending
                ]
                changes.append(
                    RepositoryEdit(
                        path or self._resource_path(kind, resource_id),
                        record.revision if record else None,
                        resource,
                    )
                )

                def retry(message):
                    dialog.show_error(message)
                    edit()

                self._save_details(identity, details, changes, on_failure=retry)
                return

        edit()

    def _edit_template(self, identity, details, path):
        record = (
            next((item for item in details.snapshot.files if item.path == path), None)
            if path
            else None
        )
        if path and (record is None or not isinstance(record.definition, definitions.Script)):
            details.show_error(tr("The selected definition is no longer available."))
            return
        if record:
            script = record.definition
        else:
            now = datetime.now(timezone.utc)
            script = definitions.Script(uuid4().hex, "", getpass.getuser(), now, now, ())
        session = ScriptEditingSession(RepositoryTemplateDraft(details.snapshot), script)
        editor = RepositoryTemplateEditor(
            details, session, action_catalogues=self.action_catalogues
        )

        def publish(changes):
            if self.view.busy:
                editor.save_failed(tr("Another repository operation is in progress."))
                return
            try:
                self._save_details(
                    identity,
                    details,
                    changes,
                    on_failure=editor.save_failed,
                    on_success=editor.saved_snapshot,
                )
            except Exception:
                editor.save_failed(tr("Could not start saving the repository."))

        editor.save_requested.connect(publish)
        editor.exec()
        editor.deleteLater()

    def _remove_resource(self, identity, details, path):
        if self.view.busy:
            return
        record = next((item for item in details.snapshot.files if item.path == path), None)
        if record is None:
            details.show_error(tr("The selected definition is no longer available."))
            return
        resource = record.definition
        if isinstance(resource, definitions.Variable):
            kind, resource_id = "variable", resource.key
        elif isinstance(resource, definitions.Command):
            kind, resource_id = "command", resource.id
        elif isinstance(resource, definitions.Script):
            kind, resource_id = "script", resource.id
        else:
            return
        content = details.snapshot.content
        dependents = (
            usages(resource_id, commands=content.commands, scripts=content.scripts, kind=kind)
            if kind != "script"
            else ()
        )
        if dependents:
            details.show_error(tr("Used by: ") + ", ".join(dependents))
            return
        if confirm(details, tr("Remove definition"), tr("Remove the selected definition?")):
            self._save_details(identity, details, (RepositoryEdit(path, record.revision, None),))

    def configure_remote(self, identity):
        dialog = RepositoryRemoteDialog(self.view)
        if not dialog.exec():
            return
        remote = dialog.remote.text().strip()
        configured_git = app_settings.get(AppSettings.script_git_path)

        def work():
            git = resolve_git(configured_git)
            service = RepositoryOperations(self.root, identity, git)
            service.configure_remote(remote)
            status = service.overview()
            return RepositoryCheckout(self.root, git).list_checkouts(), status

        def display(result):
            snapshot, status = result
            self.view.show_checkouts(snapshot)
            self.view.show_status(identity, status)

        self._run(work, display=display)

    def synchronize(self, identity):
        configured_git = app_settings.get(AppSettings.script_git_path)

        def work():
            git = resolve_git(configured_git)
            status = RepositoryOperations(self.root, identity, git).synchronize()
            try:
                return RepositoryCheckout(self.root, git).list_checkouts(), status
            except (OSError, ValueError, RuntimeError):
                raise RepositoryPushStatusError(
                    "Synchronization completed; status refresh failed"
                ) from None

        def display(result):
            snapshot, status = result
            self.view.show_checkouts(snapshot)
            self.view.show_status(identity, status)

        def failed(error):
            if isinstance(error, RepositoryConflictError):
                entry = next(
                    (entry for entry in self.view.entries if entry.identity == identity), None
                )
                name = entry.content.metadata.name if entry else str(self.root / identity)
                self.view.show_conflict(identity, name)
            else:
                self._error(error)

        self._run(work, display=display, on_error=failed)

    def disconnect_repository(self, identity):
        if not confirm(
            self.view,
            tr("Disconnect repository"),
            tr("Disconnect this repository? Its local files will be kept."),
        ):
            return

        def work():
            service = RepositoryCheckout(self.root, Path("git"))
            service.disconnect(identity)
            return service.list_checkouts()

        self._run(work)

    def preview_removal(self, identity):
        configured_git = app_settings.get(AppSettings.script_git_path)

        def work():
            return RepositoryOperations(
                self.root, identity, resolve_git(configured_git)
            ).preview_removal()

        self._run(work, display=self._confirm_removal)

    def _confirm_removal(self, preview):
        dialog = RepositoryRemovalDialog(self.view, preview)
        if not dialog.exec():
            return
        configured_git = app_settings.get(AppSettings.script_git_path)

        def work():
            git = resolve_git(configured_git)
            RepositoryOperations(self.root, preview.identity, git).remove_checkout(preview)
            return RepositoryCheckout(self.root, git).list_checkouts()

        self._run(work)

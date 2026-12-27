"""Connect the unified script view to published definitions and execution services."""

import getpass
from dataclasses import fields, replace
from datetime import datetime, timezone
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

from pylizlib.core.os.paths.safety import assert_no_link_components
from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QProgressDialog
from shiboken6 import isValid

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.controller.repositories import RepositoryManagerController
from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_draft import DefinitionDraft
from snappy.model.script_management.definition_store import (
    DefinitionKey,
    DefinitionKind,
    definition_key,
)
from snappy.model.script_management.exchange_file import (
    export_exchange,
    preview_exchange,
    target_revision,
    verify_exchange_preview,
)
from snappy.model.script_management.execution_history import (
    LIVE_EXECUTION_PHASES,
    ExecutionSummary,
)
from snappy.model.script_management.execution_inspection import (
    inspect_execution,
)
from snappy.model.script_management.execution_local_copy import restore_retained_tree_version
from snappy.model.script_management.execution_publication import ExecutionPublications
from snappy.model.script_management.execution_tree_publication import (
    pending_tree_publications,
    recover_tree_publication,
    recover_tree_publications,
)
from snappy.model.script_management.execution_tree_versions import (
    RetainedTreeSizeCancelled,
    delete_retained_tree_version,
    measure_retained_tree_version_size,
    remove_retained_tree_version_reference,
    retained_tree_version,
    retained_tree_versions,
)
from snappy.model.script_management.imported_script import ImportedScriptSession
from snappy.model.script_management.repository_checkout import RepositoryCheckout
from snappy.model.script_management.repository_edits import RepositoryEdits
from snappy.model.script_management.repository_exchange import (
    missing_exchange_references,
    repository_collision_differences,
    repository_exchange_collisions,
    resolve_repository_exchange,
    verify_repository_snapshot,
)
from snappy.model.script_management.repository_operations import RepositoryOperations
from snappy.model.script_management.script_editing import ScriptEditingSession
from snappy.model.script_management.template_copy import copy_template
from snappy.model.script_management.template_session import TemplateScriptSession
from snappy.view.common.dialogs import (
    choose_detailed_item,
    choose_item,
    choose_three,
    confirm,
    show_message,
)
from snappy.view.common.script_errors import describe_script_error, unavailable_definition_detail
from snappy.view.definition_manager import DefinitionManagerDialog
from snappy.view.dependency_review import DependencyReviewDialog
from snappy.view.exchange_options import ExchangeOptionsDialog
from snappy.view.script_editor import ScriptEditor
from snappy.view.script_interactions import ScriptInteractions
from snappy.view.script_workspace import ScriptWorkspace
from snappy.view.terminal_manager import TerminalManager


class _Signals(QObject):
    completed = Signal(object, object)


class _Job(QRunnable):
    def __init__(self, work):
        super().__init__()
        self.work = work
        self.signals = _Signals()

    def run(self):
        try:
            self.signals.completed.emit(self.work(), None)
        except Exception as error:
            self.signals.completed.emit(None, error)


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
    commands = tuple(item for item in resources.values() if isinstance(item, d.Command))
    scripts = tuple(item for item in resources.values() if isinstance(item, d.Script))
    if isinstance(resource, d.Variable):
        affected = tuple(item for item in commands if resource.key in item.variables)
    elif isinstance(resource, d.Command):
        affected = tuple(item for item in commands if item.id == resource.id)
    else:
        return ()
    result = [f"Command: {item.name} ({item.id})" for item in affected]
    identities = {item.id for item in affected}
    for script in scripts:
        if any(
            isinstance(node, d.RunCommand) and node.command_id in identities
            for node in script.nodes
        ):
            status = (
                tr("automatic starts enabled")
                if script.automatic_enabled
                else tr("automatic starts disabled")
            )
            result.append(f"Script: {script.name} ({script.id}; {status})")
    return tuple(result)


def _copy_local_definition(resource, resources):
    """Give an imported variable or command a fresh, valid local identity."""
    keys = set(resources)
    if isinstance(resource, d.Variable):
        base = f"{resource.key}_COPY"
        identity, suffix = base, 2
        key = DefinitionKey(DefinitionKind.VARIABLE, identity)
        while key in keys:
            identity, suffix = f"{base}_{suffix}", suffix + 1
            key = DefinitionKey(DefinitionKind.VARIABLE, identity)
        return replace(resource, key=identity)
    identity = uuid4().hex
    key = DefinitionKey(DefinitionKind.COMMAND, identity)
    while key in keys:
        identity = uuid4().hex
        key = DefinitionKey(DefinitionKind.COMMAND, identity)
    return replace(resource, id=identity)


class ScriptWorkspaceController(QObject):
    """Orchestrate one view, with filesystem work on background workers.

    Runs are identified individually. The controller checks again before
    deleting a script or dismissing history, because the state can change while
    a confirmation dialog is open. It does not subscribe to catalogue events;
    that is done once at the application integration boundary.
    """

    active_changed = Signal(int)
    scripts_changed = Signal(object)

    def __init__(self, store, history, service, *, parent=None):
        super().__init__(parent)
        self.store, self.history, self.service = store, history, service
        self.view = ScriptWorkspace()
        if hasattr(service, "input_requested"):
            self.interactions = ScriptInteractions(
                service,
                self.view,
                lambda: self.store.environment.action_catalogues if self.store.environment else (),
            )
            service.phase_changed.connect(self.refresh)
        self.terminals = TerminalManager(
            service,
            self.view,
            keep_running=app_settings.get(AppSettings.script_terminal_close_behavior) == "keep",
        )
        AppSettings.script_terminal_close_behavior.valueChanged.connect(self._terminal_preference)
        self.pool = QThreadPool(self)
        self._jobs = set()
        self._editors = set()
        self._refresh_version = 0
        self._refresh_pending = False
        self._pending_starts = {}
        self._repository_jobs = 0
        self._repository_manager = None
        self.view.create_requested.connect(self.create)
        self.view.import_requested.connect(self.import_script)
        self.view.template_requested.connect(self.create_from_template)
        self.view.history_requested.connect(self.show_history)
        self.view.edit_requested.connect(self.edit)
        self.view.export_requested.connect(self.export_script)
        self.view.remove_requested.connect(self.remove)
        self.view.play_requested.connect(self.play)
        self.view.enabled_requested.connect(self.set_enabled)
        self.view.stop_requested.connect(self.stop)
        self.view.dismiss_requested.connect(self.dismiss)
        self.view.detail_requested.connect(self.detail)
        self.view.history_refresh_requested.connect(self._poll_history)
        self.view.history_page_requested.connect(lambda: self.refresh(history_poll=True))
        self.view.history_detail_requested.connect(lambda _: self.refresh(history_poll=True))
        self.view.history_folder_requested.connect(self._open_run_folder)
        self.view.history_logs_requested.connect(self._open_run_logs)
        self.view.history_recovery_requested.connect(self._review_recovery)
        self.view.tree_recovery_requested.connect(self._review_tree_recovery)
        self.view.history_terminal_requested.connect(self.terminals.reopen)
        self.view.variables_requested.connect(lambda: self.manage(DefinitionKind.VARIABLE))
        self.view.commands_requested.connect(lambda: self.manage(DefinitionKind.COMMAND))
        self.view.repositories_requested.connect(self.manage_repositories)
        service.finished.connect(self._run_finished)
        service.start_failed.connect(self._start_failed)
        service.stopping.connect(lambda _: self.refresh())
        service.pool.node_status.connect(lambda *_: self.refresh())
        self.refresh()

    def _terminal_preference(self, value):
        self.terminals.keep_running = value == "keep"

    def _submit(self, work, callback, *, finally_call=None, on_error=None):
        job = _Job(work)
        self._jobs.add(job)
        job.signals.completed.connect(
            lambda result, error: self._done(job, callback, result, error, finally_call, on_error),
            Qt.ConnectionType.QueuedConnection,
        )
        self.pool.start(job)

    def _done(self, job, callback, result, error, finally_call, on_error):
        self._jobs.discard(job)
        try:
            if isValid(self.view):
                if error is not None:
                    (on_error or self._error)(error)
                else:
                    callback(result)
        except Exception as failure:
            if isValid(self.view):
                self._error(failure)
        finally:
            if finally_call is not None:
                finally_call()

    def _error(self, error):
        if isValid(self.view):
            show_message(self.view, tr("Scripts"), describe_script_error(error))

    def refresh(self, *, history_poll=False):
        """Refresh published definitions and history outside the GUI thread."""
        self._refresh_pending = True
        self._refresh_version += 1
        version = self._refresh_version
        history_dialog = self.view.history_dialog
        page_index = history_dialog.page_index if history_dialog is not None else 0
        search = history_dialog.search.text() if history_dialog is not None else ""
        status = history_dialog.filter.currentData() if history_dialog is not None else ""
        phase_ids = None
        excluded_phase_ids = None
        if status in LIVE_EXECUTION_PHASES:
            active_phases = tuple(
                (run_id, "stopping" if phase == "aborting" else phase)
                for run_id, _, phase in self.service.active_details()
            )
            if status == "running":
                excluded_phase_ids = tuple(
                    run_id for run_id, phase in active_phases if phase != "running"
                )
            else:
                phase_ids = tuple(run_id for run_id, phase in active_phases if phase == status)
        selected_id = (
            history_dialog.requested_selection_id() if history_dialog is not None else None
        )

        def read():
            history = self._read_execution_history(
                page_index=page_index,
                search=search,
                status=status,
                selected_id=selected_id,
                phase_ids=phase_ids,
                excluded_phase_ids=excluded_phase_ids,
            )
            if history_poll:
                return None, None, history, ()
            snapshot = self.store.snapshot()
            commands = {
                record.definition.id: record.definition.name
                for record in snapshot.definitions.values()
                if isinstance(record.definition, d.Command)
            }
            scripts = tuple(
                sorted(
                    (
                        record.definition
                        for record in snapshot.definitions.values()
                        if isinstance(record.definition, d.Script)
                    ),
                    key=lambda script: (script.name.casefold(), script.id),
                )
            )
            unavailable = tuple(
                unavailable_definition_detail(item) for item in snapshot.unavailable
            )
            recovery = tuple(
                f"{path} — {problem.reason}"
                for problem in snapshot.recovery
                for path in problem.material
            )
            return scripts, commands, history, (*unavailable, *recovery)

        def display(result):
            if version != self._refresh_version:
                return
            scripts, commands, history, issues = result
            entries, total_count, selected_detail, loaded_page_index = history
            if history_poll:
                scripts = self.view.scripts
            active = self.service.active_details()
            known = {entry.id for entry in entries}
            names = {script.id: script.name for script in scripts}
            definitions = {script.id: script for script in scripts}
            pending = tuple(
                ExecutionSummary(
                    run_id,
                    script_id,
                    names.get(script_id, script_id),
                    "",
                    "",
                    tr("Preparing"),
                    None,
                    phase,
                    "",
                    None,
                    definitions.get(script_id),
                )
                for run_id, script_id, phase in active
                if run_id not in known
            )
            if not history_poll:
                self.view.update_scripts(scripts, commands)
                self.view.update_definition_issues(issues)
            self.view.update_runs(
                (*pending, *entries),
                tuple(run_id for run_id, _, _ in active),
                active_phases={run_id: phase for run_id, _, phase in active},
                terminals=tuple(self.terminals.windows),
                total_count=total_count + len(pending),
                page_index=loaded_page_index,
                detail=selected_detail,
            )
            self.active_changed.emit(len(active))
            if not history_poll:
                self.scripts_changed.emit(scripts)

        def finish():
            if version == self._refresh_version:
                self._refresh_pending = False

        self._submit(read, display, finally_call=finish)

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

        self._submit(make, self._show_editor)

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
                    self._show_editor(
                        TemplateScriptSession(draft, review.resource, edits, snapshot)
                    )

            self._submit(lambda: (edits.inspect(), DefinitionDraft(self.store)), choose_template)

        self._submit(
            lambda: RepositoryCheckout(root, Path("git")).list_checkouts(), choose_repository
        )

    def _remap_template_snapshots(self, script):
        environment = self.store.environment
        if environment is None:
            return script
        available = environment.catalogues
        options = {
            (catalogue.id, snapshot.id): snapshot
            for catalogue in environment.action_catalogues
            for snapshot in catalogue.snapshots
        }
        pairs = [
            (catalogue, snapshot)
            for catalogue, snapshots in available.items()
            for snapshot in sorted(snapshots)
        ]
        remapped = {}

        def select(node, catalogue, snapshot):
            key = (catalogue, snapshot)
            if snapshot in available.get(catalogue, ()):
                return key
            if key in remapped:
                return remapped[key]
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
            remapped[key] = pairs[labels.index(choice)]
            return remapped[key]

        nodes = []
        for node in script.nodes:
            bound = {item.field for item in script.field_bindings if item.node_id == node.id}
            if isinstance(node, d.AutomaticTrigger) and node.snapshot_ids:
                selected = [select(node, node.catalogue_id, value) for value in node.snapshot_ids]
                if None in selected:
                    return None
                catalogues = {item[0] for item in selected}
                if len(catalogues) != 1:
                    show_message(
                        self.view,
                        tr("From repository"),
                        tr("The replacement snapshots must belong to one catalogue."),
                    )
                    return None
                node = replace(
                    node,
                    catalogue_id=selected[0][0],
                    snapshot_ids=tuple(dict.fromkeys(item[1] for item in selected)),
                )
            elif isinstance(node, d.InstallSnapshot) or (
                isinstance(node, d.CreateBackup)
                and node.source is d.TargetSource.CONFIGURED
                and "snapshot" not in bound
            ):
                selected = select(node, node.catalogue_id, node.snapshot_id)
                if selected is None:
                    return None
                node = replace(node, catalogue_id=selected[0], snapshot_id=selected[1])
            elif (
                "path" not in bound
                and isinstance(node, (d.ReplaceText, d.ReplaceRegex, d.SetIni, d.SetJson))
                and node.target is not None
                and node.target.location is d.FileLocation.SNAPSHOT_FOLDER
                and node.target.association_source is d.AssociationSource.CONFIGURED_SNAPSHOT
            ):
                target = node.target
                selected = select(node, target.catalogue_id, target.snapshot_id)
                if selected is None:
                    return None
                snapshot = options.get(selected)
                folders = snapshot.folders if snapshot else ()
                folder_id = target.folder_id
                if selected != (target.catalogue_id, target.snapshot_id) and folder_id not in {
                    key for key, _ in folders
                }:
                    if not folders:
                        show_message(
                            self.view,
                            tr("From repository"),
                            tr("The replacement snapshot has no selectable folders.")
                            + "\n"
                            + node.name,
                        )
                        return None
                    labels = [f"{path} — {key}" for key, path in folders]
                    folder = choose_item(
                        self.view, tr("Select a folder in the replacement snapshot"), labels
                    )
                    if folder is None:
                        return None
                    folder_id = folders[labels.index(folder)][0]
                node = replace(
                    node,
                    target=replace(
                        target,
                        catalogue_id=selected[0],
                        snapshot_id=selected[1],
                        folder_id=folder_id,
                    ),
                )
            nodes.append(node)
        return replace(script, nodes=tuple(nodes))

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
            self._show_editor(ImportedScriptSession(draft, dialog.resource, preview))

        self._submit(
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

                self._submit(
                    write,
                    lambda _: show_message(parent, tr("Export JSON"), tr("Export completed.")),
                )

            self._submit(lambda: target_revision(path), confirm_destination)

        self._submit(self.store.snapshot, show)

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

                    self._submit(
                        publish,
                        lambda _: show_message(parent, tr("Repository"), tr("Export completed.")),
                    )

                review_collision(0, {})

            self._submit(inspect, confirm_plan)

        self._submit(lambda: RepositoryCheckout(root, Path("git")).list_checkouts(), choose)

    def _open_editor(self, script):
        self._submit(
            lambda: ScriptEditingSession(DefinitionDraft(self.store), script), self._show_editor
        )

    def _show_editor(self, session):
        editor = ScriptEditor(self.view, session)
        self._editors.add(editor)
        editor.saved.connect(self.refresh)
        editor.finished.connect(lambda _: self._editors.discard(editor))
        editor.show()
        return editor

    def close_editors(self):
        """Ask each open editor to close, respecting its unsaved-change choice."""
        return all(editor.close() for editor in tuple(self._editors) if editor.isVisible())

    def _track_repository_job(self, change):
        self._repository_jobs += change

    def manage_repositories(self):
        manager = self._repository_manager
        if manager is not None and isValid(manager.view) and manager.view.isVisible():
            manager.open()
            return
        manager = RepositoryManagerController(
            self.view,
            self.store.repositories_dir,
            self._submit,
            self._track_repository_job,
            action_catalogues=(
                self.store.environment.action_catalogues if self.store.environment else ()
            ),
        )
        self._repository_manager = manager
        manager.view.destroyed.connect(lambda *_: setattr(self, "_repository_manager", None))
        manager.open()

    def manage(self, kind):
        self._submit(
            lambda: DefinitionDraft(self.store), lambda draft: self._show_manager(draft, kind)
        )

    def _show_manager(self, draft, kind):
        manager = DefinitionManagerDialog(self.view, draft, kind, publish_immediately=True)
        manager.published.connect(self.refresh)
        manager.export_requested.connect(lambda key: self.export_definition(key, manager))
        manager.import_requested.connect(lambda: self.import_definition(manager))
        manager.exec()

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
                self._review_imported_definition(
                    manager,
                    preview.exchange,
                    lambda: verify_exchange_preview(preview),
                    str(preview.path),
                )

            self._submit(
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
                self._review_imported_definition(
                    manager,
                    exchange,
                    lambda: verify_repository_snapshot(edits, snapshot),
                    f"{snapshot.content.metadata.name} — {identity}",
                )

            self._submit(
                edits.inspect,
                choose_definition,
                on_error=lambda e: manager.show_error(describe_script_error(e)),
            )

        self._submit(
            lambda: RepositoryCheckout(root, Path("git")).list_checkouts(),
            choose_repository,
            on_error=lambda e: manager.show_error(describe_script_error(e)),
        )

    def _review_imported_definition(self, manager, exchange, check, origin=""):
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
                resource = _copy_local_definition(resource, resources)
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

    def remove(self, script_id):
        if self.service.active_ids(script_id) or self._pending_starts.get(script_id, 0):
            self._error(tr("Stop active executions before removing this script."))
            return
        if not confirm(self.view, tr("Remove script"), tr("Remove the selected script?")):
            return
        if self._pending_starts.get(script_id, 0) or not self.service.block_script(script_id):
            self._error(tr("An execution started. Stop it before removing this script."))
            return

        def delete():
            draft = DefinitionDraft(self.store)
            draft.remove(DefinitionKey(DefinitionKind.SCRIPT, script_id))
            draft.save()

        removed = [False]

        def complete(_):
            removed[0] = True
            self.refresh()

        def release_failed():
            if not removed[0]:
                self.service.unblock_script(script_id)

        try:
            self._submit(delete, complete, finally_call=release_failed)
        except Exception:
            self.service.unblock_script(script_id)
            raise

    def set_enabled(self, script_id, enabled):
        """Publish the single automatic-start switch without stopping active runs."""

        def save():
            if not enabled:
                self.store.disable_automation(script_id)
                return
            draft = DefinitionDraft(self.store)
            key = DefinitionKey(DefinitionKind.SCRIPT, script_id)
            record = draft.base.definitions.get(key)
            if record is None:
                raise ValueError(tr("The script is no longer available."))
            draft.put(
                replace(
                    record.definition,
                    automatic_enabled=enabled,
                    modified_at=datetime.now(timezone.utc),
                )
            )
            draft.save()

        self.view.set_automatic_pending(script_id)
        self._submit(save, lambda _: None, finally_call=self.refresh)

    def play(self, script_id):
        def prepare():
            snapshot = self.store.snapshot()
            record = snapshot.definitions.get(DefinitionKey(DefinitionKind.SCRIPT, script_id))
            if record is None:
                raise ValueError(tr("The script is no longer available."))
            trigger = next(
                (node for node in record.definition.nodes if isinstance(node, d.ManualTrigger)),
                None,
            )
            if trigger is None:
                raise ValueError(tr("This script has no manual start."))
            from snappy.model.script_management.execution_snapshot import prepare_from_snapshot

            return prepare_from_snapshot(snapshot, script_id, trigger.id)

        def start(prepared):
            self.service.start(prepared)
            self.refresh()

        self._pending_starts[script_id] = self._pending_starts.get(script_id, 0) + 1

        def finished_preparing():
            self._pending_starts[script_id] -= 1
            if not self._pending_starts[script_id]:
                del self._pending_starts[script_id]

        try:
            self._submit(prepare, start, finally_call=finished_preparing)
        except Exception:
            finished_preparing()
            raise

    def has_active_work(self):
        """Include launches still preparing as well as running executions."""
        return bool(self._pending_starts or self._repository_jobs or self.service.active_ids())

    def stop(self, run_id):
        if not self.service.stop(run_id):
            self._error(tr("This execution is no longer active."))
        self.refresh()

    def dismiss(self, run_id):
        if run_id in self.service.active_ids():
            self._error(tr("An active execution cannot be removed."))
            return

        def dismiss_finished():
            if ExecutionPublications(self.history).has_unresolved(run_id):
                raise ValueError(tr("Review the recovery copies before removing this execution."))
            return self.history.dismiss_finished(run_id)

        self._submit(dismiss_finished, self._dismissed)

    def _dismissed(self, removed):
        if not removed:
            self._error(tr("This execution is active or no longer available."))
        self.refresh()

    def _read_execution_history(
        self,
        *,
        page_index=0,
        search="",
        status="",
        selected_id=None,
        phase_ids=None,
        excluded_phase_ids=None,
    ):
        ExecutionPublications(self.history)
        entries, total_count = self.history.entries_page(
            limit=50,
            offset=page_index * 50,
            search=search,
            status=status,
            include_recovery=True,
            phase_ids=phase_ids,
            excluded_phase_ids=excluded_phase_ids,
        )
        if selected_id and not any(entry.id == selected_id for entry in entries):
            offset = self.history.entry_offset(
                selected_id,
                search=search,
                status=status,
                include_recovery=True,
                phase_ids=phase_ids,
                excluded_phase_ids=excluded_phase_ids,
            )
            if offset is not None:
                page_index = offset // 50
                entries, total_count = self.history.entries_page(
                    limit=50,
                    offset=page_index * 50,
                    search=search,
                    status=status,
                    include_recovery=True,
                )
        detail = None
        if selected_id and any(entry.id == selected_id for entry in entries):
            entry = self.history.entry(selected_id)
            if entry is not None:
                detail = inspect_execution(entry)
        return entries, total_count, detail, page_index

    def _review_recovery(self, run_id):
        def show(records):
            parent = self.view.history_dialog
            if parent is None:
                return
            pending = [record for record in records if record.state != "resolved"]
            if not pending:
                show_message(parent, tr("Recovery copies"), tr("No recovery copies need review."))
                return
            labels = [f"{record.path} — {record.node_id}" for record in pending]
            selected = choose_item(parent, tr("Recovery copies"), labels)
            if selected is None:
                return
            record = pending[labels.index(selected)]
            outcome = {
                "published": tr("Replacement published"),
                "not_published": tr("Replacement not published"),
                "uncertain": tr("Replacement outcome uncertain"),
            }[record.state]
            choice = choose_three(
                parent,
                tr("Recovery copies"),
                f"{outcome}\n{record.path}\n{record.recovery_path}\n\n"
                + tr("Marking this record as reviewed allows normal cleanup to resume."),
                tr("Open recovery folder"),
                tr("Mark as reviewed"),
            )
            if choice == 1:
                path = record.recovery_path
                try:
                    assert_no_link_components(path)
                    if not path.is_file():
                        raise FileNotFoundError(path)
                    if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent))):
                        raise OSError("Could not open recovery folder")
                except (OSError, ValueError):
                    show_message(parent, tr("Recovery copies"), tr("Recovery copy is unavailable."))
            elif choice == 2:
                self._submit(
                    lambda: ExecutionPublications(self.history).acknowledge(run_id, record.node_id),
                    lambda _: self.refresh(),
                )

        self._submit(lambda: ExecutionPublications(self.history).records(run_id), show)

    def _review_tree_recovery(self):
        def load():
            return (
                pending_tree_publications(self.history.locks),
                retained_tree_versions(self.history.locks),
            )

        def show(result):
            records, versions = result
            items = []
            for record in records:
                destination = ", ".join(str(entry.destination) for entry in record.entries)
                scope = destination or record.stage or record.journal
                items.append(("publication", record, f"{scope} — {record.journal.name}"))
            for version in versions:
                destination = (
                    str(version.destination)
                    if version.destination is not None
                    else tr("Unavailable")
                )
                size = (
                    f"{tr('Recorded size:')} {version.size_bytes} bytes"
                    if version.size_bytes is not None
                    else tr("Unavailable")
                )
                version_label = (
                    tr("Rollback copy") if version.role == "rollback" else tr("Previous version")
                )
                items.append(
                    (
                        "retained",
                        version,
                        f"{version_label} — {destination} — {size} — {version.id[:8]}",
                    )
                )
            if not items:
                show_message(
                    self.view,
                    tr("Recovery copies"),
                    tr("No recovery copies need review."),
                )
                return
            selected = choose_item(
                self.view, tr("Recovery copies"), [label for _, _, label in items]
            )
            if selected is None:
                return
            kind, record, _ = items[[label for _, _, label in items].index(selected)]
            if kind == "retained":
                version = record
                rollback_copy = version.role == "rollback"
                size = (
                    str(version.size_bytes) if version.size_bytes is not None else tr("Unavailable")
                )
                path_label = (
                    tr("Retained copy path:") if rollback_copy else tr("Previous version path:")
                )
                details = (
                    f"{tr('Current destination:')} {version.destination or tr('Unavailable')}\n"
                    f"{path_label} {version.recovery_path or tr('Unavailable')}\n"
                    f"{tr('Created:')} {version.created_at or tr('Unavailable')}\n"
                    f"{tr('Recorded size:')} "
                    f"{size} bytes\n"
                    f"{tr('Recovery state:')} "
                    f"{tr('Ready') if version.status == 'valid' else tr('Damaged')}"
                )
                if version.problem:
                    details += f"\n{tr('Problem:')} {version.problem}"
                if version.status != "valid":
                    verify_label = tr("Verify retained copy again")
                    remove_reference_label = tr("Remove registry reference")
                    choices = (
                        (verify_label, remove_reference_label) if version.id != "unknown" else ()
                    )
                    choice = (
                        choose_detailed_item(
                            self.view,
                            tr("Recovery copies"),
                            details,
                            choices,
                        )
                        if choices
                        else None
                    )
                    if not choices:
                        show_message(self.view, tr("Recovery copies"), details)
                    elif choice == verify_label:

                        def verify_again():
                            return retained_tree_version(self.history.locks, version.id)

                        def show_verification(updated):
                            state = tr("Ready") if updated.status == "valid" else tr("Damaged")
                            result = (
                                f"{tr('Verification result:')} {state}\n"
                                f"{updated.recovery_path or tr('Unavailable')}"
                            )
                            if updated.problem:
                                result += f"\n{tr('Problem:')} {updated.problem}"
                            show_message(self.view, tr("Recovery copies"), result)

                        self._submit(verify_again, show_verification)
                    elif choice == remove_reference_label:
                        if confirm(
                            self.view,
                            tr("Recovery copies"),
                            tr("Removing this reference leaves files untouched. Continue?"),
                        ):
                            self._submit(
                                lambda: remove_retained_tree_version_reference(
                                    self.history.locks, version.id
                                ),
                                lambda _: show_message(
                                    self.view,
                                    tr("Recovery copies"),
                                    tr(
                                        "Registry reference removed. "
                                        "The files on disk were left unchanged."
                                    ),
                                ),
                            )
                    return
                if (
                    not rollback_copy and version.destination is None
                ) or version.recovery_path is None:
                    show_message(self.view, tr("Recovery copies"), details)
                    return
                open_label = (
                    tr("Open retained copy folder")
                    if rollback_copy
                    else tr("Open previous version folder")
                )
                measure_label = tr("Calculate current size")
                delete_label = (
                    tr("Delete retained copy") if rollback_copy else tr("Delete previous version")
                )
                choices = [open_label, measure_label]
                if not rollback_copy:
                    choices.append(tr("Restore previous version"))
                choices.append(delete_label)
                choice = choose_detailed_item(
                    self.view,
                    tr("Recovery copies"),
                    details,
                    tuple(choices),
                )
                if choice == open_label:
                    try:
                        path = version.recovery_path
                        assert_no_link_components(path)
                        folder = path if path.is_dir() else path.parent
                        if not folder.is_dir() or not QDesktopServices.openUrl(
                            QUrl.fromLocalFile(str(folder))
                        ):
                            raise OSError("Could not open previous version folder")
                    except (OSError, ValueError):
                        show_message(
                            self.view,
                            tr("Recovery copies"),
                            tr("Recovery copy is unavailable."),
                        )
                elif choice == measure_label:
                    cancelled = Event()
                    scanned_entries = [0]
                    progress = QProgressDialog(
                        tr("Scanning retained copy..."),
                        tr("Cancel"),
                        0,
                        0,
                        self.view,
                    )
                    progress.setWindowModality(Qt.WindowModality.WindowModal)
                    progress.setMinimumDuration(0)
                    progress.canceled.connect(cancelled.set)
                    timer = QTimer(progress)
                    timer.setInterval(100)
                    timer.timeout.connect(
                        lambda: progress.setLabelText(
                            tr("Scanned {count} entries").format(count=scanned_entries[0])
                        )
                    )
                    timer.start()
                    progress.show()

                    def measure_size():
                        return measure_retained_tree_version_size(
                            self.history.locks,
                            version.id,
                            is_cancelled=cancelled.is_set,
                            on_entry=lambda: scanned_entries.__setitem__(0, scanned_entries[0] + 1),
                        )

                    def show_measured_size(size):
                        show_message(
                            self.view,
                            tr("Recovery copies"),
                            f"{tr('Measured size:')} {size} bytes",
                        )

                    def close_progress():
                        timer.stop()
                        progress.close()

                    def show_measure_error(error):
                        if not isinstance(error, RetainedTreeSizeCancelled):
                            self._error(error)

                    self._submit(
                        measure_size,
                        show_measured_size,
                        finally_call=close_progress,
                        on_error=show_measure_error,
                    )
                elif not rollback_copy and choice == tr("Restore previous version"):

                    def restore():
                        return restore_retained_tree_version(
                            version.id,
                            SimpleNamespace(is_cancelled=False),
                            protected=(
                                *getattr(self.service, "protected", ()),
                                *getattr(self.service, "storage_paths", ()),
                            ),
                            locks=self.history.locks,
                        )

                    self._submit(
                        restore,
                        lambda _: show_message(
                            self.view,
                            tr("Recovery copies"),
                            tr("Previous version restored."),
                        ),
                    )
                elif choice == delete_label and confirm(
                    self.view,
                    tr("Recovery copies"),
                    tr(
                        "Deleting this retained copy cannot be undone. Continue?"
                        if rollback_copy
                        else "Deleting this previous version cannot be undone. Continue?"
                    ),
                ):
                    self._submit(
                        lambda: delete_retained_tree_version(self.history.locks, version.id),
                        lambda _: show_message(
                            self.view,
                            tr("Recovery copies"),
                            tr(
                                "Retained copy deleted."
                                if rollback_copy
                                else "Previous version deleted."
                            ),
                        ),
                    )
                return

            recovery_folder = record.stage if record.stage is not None else tr("Unavailable")
            status = {
                "valid": tr("Ready"),
                "conflict": tr("Conflict"),
                "damaged": tr("Damaged"),
                "cleanup_pending": tr("Cleanup pending"),
                "registration_pending": tr("Registration pending"),
            }.get(record.status, tr("Unavailable"))
            details = [
                f"{record.kind.title()} publication\nJournal: {record.journal}\n"
                f"Recovery folder: {recovery_folder}\n{tr('Recovery state:')} {status}"
            ]
            if record.problem:
                details.append(f"{tr('Problem:')} {record.problem}")
            for entry in record.entries:
                details.extend(
                    (
                        f"\nDestination: {entry.destination}",
                        f"Original: {entry.recovery_path}",
                        f"Replacement: {entry.replacement_path}",
                    )
                )
            choice = choose_detailed_item(
                self.view,
                tr("Recovery copies"),
                "\n".join(details),
                (
                    tr("Open recovery folder"),
                    tr("Retry this publication"),
                    tr("Retry all publications"),
                ),
            )
            if choice == tr("Open recovery folder"):
                try:
                    if record.stage is None or not record.stage.is_dir():
                        raise FileNotFoundError(record.stage)
                    assert_no_link_components(record.stage)
                    if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(record.stage))):
                        raise OSError("Could not open recovery folder")
                except (OSError, ValueError):
                    show_message(
                        self.view,
                        tr("Recovery copies"),
                        tr("Recovery copy is unavailable."),
                    )
            elif choice == tr("Retry this publication"):

                def retry():
                    unresolved = recover_tree_publication(self.history.locks, record.journal)
                    if unresolved:
                        raise OSError(
                            "Tree publication recovery still needs attention: "
                            + ", ".join(unresolved)
                        )
                    return tr("Selected recovery completed.")

                self._submit(
                    retry,
                    lambda message: show_message(
                        self.view,
                        tr("Recovery copies"),
                        message,
                    ),
                )
            elif choice == tr("Retry all publications"):

                def retry_all():
                    pending = pending_tree_publications(self.history.locks)
                    unresolved = set(recover_tree_publications(self.history.locks))
                    results = []
                    for item in pending:
                        state = (
                            tr("Recovery still needs attention")
                            if str(item.journal) in unresolved
                            else tr("Recovery completed")
                        )
                        results.append(f"{item.journal}: {state}")
                    known = {str(item.journal) for item in pending}
                    results.extend(
                        f"{path}: {tr('Recovery still needs attention')}"
                        for path in unresolved
                        if path not in known
                    )
                    return "\n".join(results) or tr("No recovery copies need review.")

                self._submit(
                    retry_all,
                    lambda message: show_message(
                        self.view,
                        tr("Recovery copies"),
                        message,
                    ),
                )

        self._submit(load, show)

    def _poll_history(self):
        # Wait for the current refresh so polling cannot invalidate a slow read.
        if not self._refresh_pending and (
            self.service.active_ids()
            or any(run.status == d.ExecutionStatus.RUNNING for run in self.view.runs)
        ):
            self.refresh(history_poll=True)

    def detail(self, run_id):
        self.view.open_history(run_id)
        self.refresh()

    def _open_run_folder(self, run_id):
        run = next((run for run in self.view.runs if run.id == run_id), None)
        if run and run.working_directory:
            QDesktopServices.openUrl(QUrl.fromLocalFile(run.working_directory))

    def _open_run_logs(self, run_id):
        run = next((run for run in self.view.runs if run.id == run_id), None)
        if run and run.log_identifier:
            paths = self.service.logs.paths(run.log_identifier)
            if paths:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths["stdout"].parent)))
            else:
                self._error(tr("Logs are no longer available for this execution."))

    def show_history(self):
        """Open execution history from the dashboard or Scripts command bar."""
        self.view.open_history()
        self.refresh()

    def _run_finished(self, *_):
        self.refresh()

    def _start_failed(self, run_id, error):
        self._error(error)
        self.refresh()

"""Connect the unified script view to published definitions and execution services."""

import getpass
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from shiboken6 import isValid

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.controller.scripts.exchange import ExchangeController
from snappy.controller.scripts.recovery import RecoveryController
from snappy.controller.scripts.repositories import RepositoryManagerController
from snappy.core.scripts import domain as d
from snappy.core.scripts.definitions.draft import DefinitionDraft
from snappy.core.scripts.definitions.store import (
    DefinitionKey,
    DefinitionKind,
)
from snappy.core.scripts.editing.session import ScriptEditingSession
from snappy.core.scripts.editing.template_copy import copy_template
from snappy.core.scripts.editing.templates import TemplateScriptSession
from snappy.core.scripts.history.store import (
    LIVE_EXECUTION_PHASES,
    ExecutionSummary,
)
from snappy.core.scripts.recovery.publication import ExecutionPublications
from snappy.core.scripts.repositories.checkout import RepositoryCheckout
from snappy.core.scripts.repositories.edits import RepositoryEdits
from snappy.core.scripts.repositories.operations import RepositoryOperations
from snappy.model.scripts.history import read_execution_history
from snappy.view.common.dialogs import (
    choose_item,
    confirm,
    show_message,
)
from snappy.view.common.script_errors import describe_script_error, unavailable_definition_detail
from snappy.view.definition_manager import DefinitionManagerDialog
from snappy.view.dependency_review import DependencyReviewDialog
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
        self.exchange = ExchangeController(
            store,
            self.view,
            submit=self._submit,
            show_editor=lambda session: self._show_editor(session),
        )
        self.view.create_requested.connect(self.create)
        self.view.import_requested.connect(self.exchange.import_script)
        self.view.template_requested.connect(self.create_from_template)
        self.view.history_requested.connect(self.show_history)
        self.view.edit_requested.connect(self.edit)
        self.view.export_requested.connect(self.exchange.export_script)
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
        self.recovery = RecoveryController(
            history,
            service,
            self.view,
            submit=self._submit,
            refresh=self.refresh,
            show_error=self.show_error,
        )
        self.view.history_recovery_requested.connect(self.recovery.review)
        self.view.tree_recovery_requested.connect(self.recovery.review_trees)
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

    def show_error(self, error):
        self._error(error)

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
            history = read_execution_history(
                self.history,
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
        manager.export_requested.connect(lambda key: self.exchange.export_definition(key, manager))
        manager.import_requested.connect(lambda: self.exchange.import_definition(manager))
        manager.exec()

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
            from snappy.core.scripts.execution.preparation import prepare_from_snapshot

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

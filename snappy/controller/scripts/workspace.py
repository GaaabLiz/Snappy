"""Connect the unified script view to published definitions and execution services."""

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from shiboken6 import isValid

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.controller.scripts.definitions import DefinitionsController
from snappy.controller.scripts.editor import EditorController
from snappy.controller.scripts.exchange import ExchangeController
from snappy.controller.scripts.execution import ExecutionController
from snappy.controller.scripts.history import HistoryController
from snappy.controller.scripts.recovery import RecoveryController
from snappy.controller.scripts.repositories import RepositoryManagerController
from snappy.core.scripts import domain as d
from snappy.core.scripts.definitions.draft import DefinitionDraft
from snappy.core.scripts.definitions.store import (
    DefinitionKey,
    DefinitionKind,
)
from snappy.core.scripts.history.store import (
    LIVE_EXECUTION_PHASES,
    ExecutionSummary,
)
from snappy.model.scripts.history import read_execution_history
from snappy.view.common.dialogs import (
    confirm,
    show_message,
)
from snappy.view.common.script_errors import describe_script_error, unavailable_definition_detail
from snappy.view.scripts.editor.dialog import ScriptEditor
from snappy.view.scripts.execution.interactions import ScriptInteractions
from snappy.view.scripts.execution.manager import TerminalManager
from snappy.view.scripts.workspace import ScriptWorkspace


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

        self._repository_jobs = 0
        self._repository_manager = None
        self.editor = EditorController(
            store,
            self.view,
            submit=self._submit,
            show_editor=lambda session: self._show_editor(session),
        )
        self.exchange = ExchangeController(
            store,
            self.view,
            submit=self._submit,
            show_editor=lambda session: self._show_editor(session),
        )
        self.definitions = DefinitionsController(
            store=store,
            view=self.view,
            submit=self._submit,
            refresh=self.refresh,
            exchange=self.exchange,
        )
        self.execution = ExecutionController(
            store=store,
            service=service,
            submit=self._submit,
            refresh=self.refresh,
            show_error=self.show_error,
        )
        self.history_controller = HistoryController(
            history=history,
            service=service,
            view=self.view,
            submit=self._submit,
            refresh=self.refresh,
            show_error=self.show_error,
        )
        self.view.create_requested.connect(self.editor.create)
        self.view.import_requested.connect(self.exchange.import_script)
        self.view.template_requested.connect(self.editor.create_from_template)
        self.view.history_requested.connect(self.show_history)
        self.view.edit_requested.connect(self.editor.edit)
        self.view.export_requested.connect(self.exchange.export_script)
        self.view.remove_requested.connect(self.remove)
        self.view.play_requested.connect(self.play)
        self.view.enabled_requested.connect(self.definitions.set_enabled)
        self.view.stop_requested.connect(self.execution.stop)
        self.view.dismiss_requested.connect(self.history_controller.dismiss)
        self.view.detail_requested.connect(self.detail)
        self.view.history_refresh_requested.connect(self._poll_history)
        self.view.history_page_requested.connect(lambda: self.refresh(history_poll=True))
        self.view.history_detail_requested.connect(lambda _: self.refresh(history_poll=True))
        self.view.history_folder_requested.connect(self.history_controller.open_run_folder)
        self.view.history_logs_requested.connect(self.history_controller.open_run_logs)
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
        self.view.variables_requested.connect(
            lambda: self.definitions.manage(DefinitionKind.VARIABLE)
        )
        self.view.commands_requested.connect(
            lambda: self.definitions.manage(DefinitionKind.COMMAND)
        )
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

    def remove(self, script_id):
        if self.service.active_ids(script_id) or self.execution.pending(script_id):
            self._error(tr("Stop active executions before removing this script."))
            return
        if not confirm(self.view, tr("Remove script"), tr("Remove the selected script?")):
            return
        if self.execution.pending(script_id) or not self.service.block_script(script_id):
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

    def has_active_work(self):
        """Include launches still preparing as well as running executions."""
        return bool(self.execution.pending() or self._repository_jobs or self.service.active_ids())

    def _poll_history(self):
        # Wait for the current refresh so polling cannot invalidate a slow read.
        if not self._refresh_pending and (
            self.service.active_ids()
            or any(run.status == d.ExecutionStatus.RUNNING for run in self.view.runs)
        ):
            self.refresh(history_poll=True)

    def _run_finished(self, *_):
        self.refresh()

    def _start_failed(self, run_id, error):
        self._error(error)
        self.refresh()

    def play(self, script_id):
        self.execution.play(script_id)

    def detail(self, run_id):
        self.history_controller.detail(run_id)

    def show_history(self):
        self.history_controller.show_history()
